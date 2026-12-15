"""Deterministic synthetic datasets for QuantCheck (equities PIT + crypto 24/7)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from quantcheck.data.loader import (
    OHLCV_OUTPUT_COLUMNS,
    UNIVERSE_OUTPUT_COLUMNS,
    load_dataset,
)
from quantcheck.data.schemas import AssetClass, DatasetBundle


@dataclass(frozen=True)
class _AssetSpec:
    asset_id: str
    symbol: str
    init_price: float
    annual_drift: float
    annual_vol: float
    base_volume: float
    base_spread_bps: float
    start_idx: int
    end_idx_excl: int  # exclusive index in calendar
    is_delisted: bool = False
    delisting_return: float | None = None
    delisting_reason: str = "active"
    dip_trap_start: int | None = None
    halt_indices: tuple[int, ...] = ()
    weekend_contraction: bool = False


def _simulate_asset_ohlcv(
    spec: _AssetSpec,
    calendar: pd.DatetimeIndex,
    rng: np.random.Generator,
    annualization: int,
    maker_fee_bps: float,
    taker_fee_bps: float,
) -> pd.DataFrame:
    """Simulate causal OHLCV bars for a single asset spec."""
    n_bars = spec.end_idx_excl - spec.start_idx
    ts_slice = calendar[spec.start_idx : spec.end_idx_excl]

    dt = 1.0 / annualization
    mu_bar = (spec.annual_drift - 0.5 * spec.annual_vol**2) * dt
    sig_bar = spec.annual_vol * np.sqrt(dt)

    # Generate close-to-close log returns
    z = rng.standard_normal(n_bars)
    log_rets = mu_bar + sig_bar * z

    # Optional distressed / dip-trap regime before bankruptcy/delisting
    if spec.dip_trap_start is not None:
        local_start = max(0, spec.dip_trap_start - spec.start_idx)
        trap_len = n_bars - local_start
        if trap_len > 0:
            # Alternating sharp drops and small dead-cat bounces to trigger oversold traps
            for k in range(local_start, n_bars):
                step = k - local_start
                if step % 5 == 0:
                    log_rets[k] = 0.015 + 0.3 * sig_bar * rng.standard_normal()
                else:
                    log_rets[k] = -0.028 + 0.5 * sig_bar * rng.standard_normal()

    closes = np.empty(n_bars, dtype=np.float64)
    opens = np.empty(n_bars, dtype=np.float64)
    highs = np.empty(n_bars, dtype=np.float64)
    lows = np.empty(n_bars, dtype=np.float64)
    volumes = np.empty(n_bars, dtype=np.float64)
    spreads = np.empty(n_bars, dtype=np.float64)

    is_weekend_arr = np.asarray(ts_slice.day_of_week.isin([5, 6]), dtype=bool)

    prev_close = spec.init_price
    for i in range(n_bars):
        global_idx = spec.start_idx + i
        if global_idx in spec.halt_indices:
            # Halted bar: flat price, zero volume
            opens[i] = prev_close
            closes[i] = prev_close
            highs[i] = prev_close
            lows[i] = prev_close
            volumes[i] = 0.0
            spreads[i] = spec.base_spread_bps * 5.0
            continue

        # Overnight / open gap around 25% of bar std
        gap = 0.25 * sig_bar * rng.standard_normal()
        open_px = max(1e-4, prev_close * np.exp(gap))
        close_px = max(1e-4, prev_close * np.exp(log_rets[i]))

        # Intraday high/low strictly enclosing [min(O, C), max(O, C)]
        wick_up = abs(rng.normal(0.0, 0.5 * sig_bar))
        wick_dn = abs(rng.normal(0.0, 0.5 * sig_bar))
        high_px = max(open_px, close_px) * np.exp(wick_up)
        low_px = max(1e-4, min(open_px, close_px) * np.exp(-wick_dn))

        # Log-normal volume around base_volume with vol sensitivity
        vol_mult = np.exp(0.30 * rng.standard_normal() - 0.5 * 0.30**2)
        vol = spec.base_volume * vol_mult
        spr = spec.base_spread_bps * (1.0 + 0.2 * abs(z[i]))

        if spec.weekend_contraction and is_weekend_arr[i]:
            # Weekend liquidity contraction: ~45% volume drop (0.55x) & 2.5x spread widening
            vol *= 0.55
            spr *= 2.5

        opens[i] = round(float(open_px), 6)
        closes[i] = round(float(close_px), 6)
        highs[i] = round(float(max(high_px, opens[i], closes[i])), 6)
        lows[i] = round(float(min(low_px, opens[i], closes[i])), 6)
        volumes[i] = round(float(max(vol, 0.0)), 4)
        spreads[i] = round(float(max(spr, 0.5)), 4)
        prev_close = closes[i]

    # Strictly causal ADV: trailing 20-bar quote-currency volume shifted by 1 bar.
    # For bar 0 (no prior bar), use initial baseline quote volume (known at listing).
    dollar_vol = closes * volumes
    adv_series = pd.Series(dollar_vol).shift(1).rolling(window=20, min_periods=1).mean()
    adv_series.iloc[0] = spec.init_price * spec.base_volume
    advs = adv_series.to_numpy(dtype=np.float64, copy=True)

    # Zero-ADV halt bars explicitly set adv = 0.0 to exercise zero-liquidity guards
    for i in range(n_bars):
        if (spec.start_idx + i) in spec.halt_indices:
            advs[i] = 0.0
            volumes[i] = 0.0

    return pd.DataFrame(
        {
            "timestamp": ts_slice,
            "asset_id": spec.asset_id,
            "symbol": spec.symbol,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": volumes,
            "adv": np.round(advs, 4),
            "spread_bps": spreads,
            "maker_fee_bps": float(maker_fee_bps),
            "taker_fee_bps": float(taker_fee_bps),
        }
    )[OHLCV_OUTPUT_COLUMNS]


def _build_universe_df(
    specs: list[_AssetSpec],
    calendar: pd.DatetimeIndex,
    asset_class: AssetClass,
) -> pd.DataFrame:
    rows = []
    for spec in specs:
        valid_from = calendar[spec.start_idx]
        if spec.is_delisted:
            valid_to = (
                calendar[spec.end_idx_excl]
                if spec.end_idx_excl < len(calendar)
                else calendar[-1] + pd.Timedelta(days=1)
            )
            delisting_date = calendar[spec.end_idx_excl - 1]
        else:
            valid_to = pd.NaT
            delisting_date = pd.NaT

        rows.append(
            {
                "asset_id": spec.asset_id,
                "symbol": spec.symbol,
                "asset_class": asset_class.value,
                "valid_from": valid_from,
                "valid_to": valid_to,
                "is_delisted": spec.is_delisted,
                "delisting_date": delisting_date,
                "delisting_return": (
                    float(spec.delisting_return) if spec.delisting_return is not None else np.nan
                ),
                "delisting_reason": spec.delisting_reason,
            }
        )
    return pd.DataFrame(rows)[UNIVERSE_OUTPUT_COLUMNS]


def _write_dataset_csvs(
    ohlcv: pd.DataFrame,
    universe: pd.DataFrame,
    output_dir: Path,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    ohlcv_out = ohlcv.copy()
    ohlcv_out["timestamp"] = ohlcv_out["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    ohlcv_out.to_csv(output_dir / "ohlcv.csv", index=False)

    uni_out = universe.copy()
    uni_out["valid_from"] = uni_out["valid_from"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    uni_out["valid_to"] = uni_out["valid_to"].apply(
        lambda x: "" if pd.isna(x) else x.strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    uni_out["delisting_date"] = uni_out["delisting_date"].apply(
        lambda x: "" if pd.isna(x) else x.strftime("%Y-%m-%dT%H:%M:%SZ")
    )
    uni_out.to_csv(output_dir / "universe.csv", index=False)


def generate_equities_pit_sample(
    seed: int = 42,
    output_dir: str | Path | None = None,
) -> DatasetBundle:
    """Generate deterministic 5-year daily equities PIT dataset (10 assets, 3 delisted, SYM_REUSE)."""
    n_days = 1260
    calendar = pd.bdate_range("2019-01-02", periods=n_days, tz="UTC")
    ss = np.random.SeedSequence(seed)

    specs = [
        _AssetSpec("EQ_ALPHA", "ALPH", 120.0, 0.11, 0.22, 1_500_000.0, 2.0, 0, n_days),
        _AssetSpec("EQ_BETA", "BETA", 85.0, 0.08, 0.24, 1_200_000.0, 2.5, 0, n_days),
        _AssetSpec("EQ_GAMMA", "GAMM", 150.0, 0.10, 0.20, 950_000.0, 2.5, 0, n_days),
        _AssetSpec(
            "EQ_DELTA",
            "DLTA",
            60.0,
            0.07,
            0.26,
            800_000.0,
            3.0,
            0,
            n_days,
            halt_indices=(500, 501),
        ),
        _AssetSpec("EQ_EPSILON", "EPSN", 95.0, 0.09, 0.19, 1_100_000.0, 2.0, 0, n_days),
        _AssetSpec("EQ_ZETA", "ZETA", 45.0, 0.06, 0.30, 700_000.0, 4.0, 0, n_days),
        # Surviving ticker-reuse successor inheriting SYM_REUSE after EQ_DISTRESSED exits at idx 630
        _AssetSpec("EQ_REUSE_NEW", "SYM_REUSE", 40.0, 0.12, 0.25, 650_000.0, 3.5, 630, n_days),
        # 3 delisted equities
        _AssetSpec(
            "EQ_FAIL_BANKRUPT",
            "FAIL",
            75.0,
            0.04,
            0.35,
            500_000.0,
            6.0,
            0,
            800,
            is_delisted=True,
            delisting_return=-1.0,
            delisting_reason="bankruptcy",
            dip_trap_start=720,
        ),
        _AssetSpec(
            "EQ_DISTRESSED",
            "SYM_REUSE",
            55.0,
            -0.05,
            0.32,
            400_000.0,
            8.0,
            0,
            630,
            is_delisted=True,
            delisting_return=-0.45,
            delisting_reason="exchange_delist",
            dip_trap_start=580,
        ),
        _AssetSpec(
            "EQ_MERGER",
            "MRGR",
            50.0,
            0.07,
            0.21,
            600_000.0,
            3.0,
            0,
            950,
            is_delisted=True,
            delisting_return=0.15,
            delisting_reason="merger",
        ),
    ]

    child_seeds = ss.spawn(len(specs))
    frames = [
        _simulate_asset_ohlcv(
            spec,
            calendar,
            np.random.default_rng(cs),
            annualization=252,
            maker_fee_bps=0.0,
            taker_fee_bps=1.0,
        )
        for spec, cs in zip(specs, child_seeds, strict=True)
    ]
    ohlcv = pd.concat(frames, ignore_index=True)
    universe = _build_universe_df(specs, calendar, AssetClass.EQUITIES)

    if output_dir is not None:
        _write_dataset_csvs(ohlcv, universe, Path(output_dir))

    return load_dataset(
        ohlcv,
        universe,
        asset_class=AssetClass.EQUITIES,
        name="equities_pit_sample",
    )


def generate_crypto_24x7_sample(
    seed: int = 1337,
    output_dir: str | Path | None = None,
) -> DatasetBundle:
    """Generate deterministic 2-year 24/7 crypto dataset (8 pairs, weekend contraction, 2 delisted)."""
    n_days = 730
    calendar = pd.date_range("2023-01-01", periods=n_days, freq="D", tz="UTC")
    ss = np.random.SeedSequence(seed)

    specs = [
        _AssetSpec(
            "BTC_USDT",
            "BTC-USDT",
            16800.0,
            0.25,
            0.52,
            35_000.0,
            3.0,
            0,
            n_days,
            weekend_contraction=True,
        ),
        _AssetSpec(
            "ETH_USDT",
            "ETH-USDT",
            1220.0,
            0.22,
            0.60,
            240_000.0,
            4.0,
            0,
            n_days,
            weekend_contraction=True,
        ),
        _AssetSpec(
            "SOL_USDT",
            "SOL-USDT",
            14.0,
            0.35,
            0.85,
            8_000_000.0,
            6.0,
            0,
            n_days,
            weekend_contraction=True,
        ),
        _AssetSpec(
            "AVAX_USDT",
            "AVAX-USDT",
            12.0,
            0.18,
            0.80,
            3_500_000.0,
            8.0,
            0,
            n_days,
            weekend_contraction=True,
        ),
        _AssetSpec(
            "LINK_USDT",
            "LINK-USDT",
            6.0,
            0.16,
            0.72,
            4_000_000.0,
            8.0,
            0,
            n_days,
            weekend_contraction=True,
        ),
        _AssetSpec(
            "ARB_USDT",
            "ARB-USDT",
            1.2,
            0.08,
            0.90,
            12_000_000.0,
            12.0,
            0,
            n_days,
            halt_indices=(300, 301),
            weekend_contraction=True,
        ),
        # 2 delisted / rugged tokens
        _AssetSpec(
            "LUNA_OLD",
            "LUNA-USDT",
            22.0,
            0.10,
            0.95,
            2_000_000.0,
            10.0,
            0,
            400,
            is_delisted=True,
            delisting_return=-1.0,
            delisting_reason="rug_pull",
            dip_trap_start=360,
            weekend_contraction=True,
        ),
        _AssetSpec(
            "ALT_ILLIQ",
            "ALT-USDT",
            0.85,
            -0.12,
            1.05,
            250_000.0,
            22.0,
            0,
            550,
            is_delisted=True,
            delisting_return=-0.85,
            delisting_reason="exchange_delist",
            dip_trap_start=510,
            halt_indices=(420, 421),
            weekend_contraction=True,
        ),
    ]

    child_seeds = ss.spawn(len(specs))
    frames = [
        _simulate_asset_ohlcv(
            spec,
            calendar,
            np.random.default_rng(cs),
            annualization=365,
            maker_fee_bps=2.0,
            taker_fee_bps=6.0,
        )
        for spec, cs in zip(specs, child_seeds, strict=True)
    ]
    ohlcv = pd.concat(frames, ignore_index=True)
    universe = _build_universe_df(specs, calendar, AssetClass.CRYPTO)

    if output_dir is not None:
        _write_dataset_csvs(ohlcv, universe, Path(output_dir))

    return load_dataset(
        ohlcv,
        universe,
        asset_class=AssetClass.CRYPTO,
        name="crypto_24x7_sample",
    )
