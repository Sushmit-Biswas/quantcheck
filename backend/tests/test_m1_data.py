"""M1 tests for data schemas, loaders, PIT mask, and deterministic synthetic datasets."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from quantcheck.data import (
    AssetClass,
    DataValidationError,
    OHLCVBar,
    UniverseInterval,
    annualization_for_asset_class,
    build_pit_mask,
    generate_crypto_24x7_sample,
    generate_equities_pit_sample,
    load_dataset,
    load_ohlcv,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASETS_DIR = REPO_ROOT / "resources" / "datasets"


def test_asset_class_annualization() -> None:
    assert AssetClass.EQUITIES.annualization_factor == 252
    assert AssetClass.CRYPTO.annualization_factor == 365
    assert annualization_for_asset_class("equities") == 252
    assert annualization_for_asset_class("crypto") == 365


def test_pydantic_bar_and_universe_validation() -> None:
    bar = OHLCVBar(
        timestamp="2023-01-01T00:00:00Z",
        asset_id="BTC_USDT",
        symbol="BTC-USDT",
        open=100.0,
        high=105.0,
        low=98.0,
        close=102.0,
        volume=500.0,
        adv=50_000.0,
        spread_bps=3.0,
    )
    assert bar.timestamp.tzinfo is not None

    with pytest.raises(ValueError, match="OHLC geometry"):
        OHLCVBar(
            timestamp="2023-01-01T00:00:00Z",
            asset_id="BTC_USDT",
            symbol="BTC-USDT",
            open=100.0,
            high=101.0,  # invalid: < close
            low=98.0,
            close=102.0,
            volume=500.0,
            adv=50_000.0,
            spread_bps=3.0,
        )

    with pytest.raises(ValueError, match="delisting_return"):
        UniverseInterval(
            asset_id="DEAD_1",
            symbol="DEAD",
            asset_class=AssetClass.EQUITIES,
            valid_from="2020-01-01T00:00:00Z",
            valid_to="2021-01-01T00:00:00Z",
            is_delisted=True,
            delisting_return=None,
        )


def test_equities_pit_sample_materialized_and_deterministic() -> None:
    bundle_disk = load_dataset(
        DATASETS_DIR / "equities_pit_sample" / "ohlcv.csv",
        DATASETS_DIR / "equities_pit_sample" / "universe.csv",
        asset_class=AssetClass.EQUITIES,
        name="equities_pit_sample",
    )
    bundle_gen = generate_equities_pit_sample(seed=42)

    assert bundle_disk.checksum == bundle_gen.checksum
    assert bundle_disk.annualization_factor == 252
    assert bundle_disk.n_assets == 10
    assert bundle_disk.n_bars == 1260
    assert bundle_disk.delisted_count == 3
    assert len(bundle_disk.survivor_assets()) == 7

    uni = bundle_disk.universe.set_index("asset_id")
    assert uni.loc["EQ_FAIL_BANKRUPT", "delisting_return"] == pytest.approx(-1.0)
    assert uni.loc["EQ_DISTRESSED", "delisting_return"] == pytest.approx(-0.45)
    assert uni.loc["EQ_MERGER", "delisting_return"] == pytest.approx(0.15)

    # SYM_REUSE across two distinct non-overlapping asset_ids
    reuse_rows = bundle_disk.universe[bundle_disk.universe["symbol"] == "SYM_REUSE"]
    assert len(reuse_rows) == 2
    assert reuse_rows["asset_id"].nunique() == 2

    # PIT mask exclusivity: EQ_DISTRESSED active before EQ_REUSE_NEW, never simultaneously True
    both_active = bundle_disk.pit_mask["EQ_DISTRESSED"] & bundle_disk.pit_mask["EQ_REUSE_NEW"]
    assert not both_active.any()
    either_active = bundle_disk.pit_mask["EQ_DISTRESSED"] | bundle_disk.pit_mask["EQ_REUSE_NEW"]
    assert either_active.all()

    # Verify 2 zero-ADV halt bars exist
    zero_adv_bars = bundle_disk.ohlcv[bundle_disk.ohlcv["adv"] == 0.0]
    assert len(zero_adv_bars) == 2
    assert (zero_adv_bars["volume"] == 0.0).all()

    # Pandas 3.1+ UTC DatetimeTZDtype check
    assert isinstance(bundle_disk.ohlcv["timestamp"].dtype, pd.DatetimeTZDtype)


def test_crypto_24x7_sample_materialized_and_weekend_liquidity() -> None:
    bundle_disk = load_dataset(
        DATASETS_DIR / "crypto_24x7_sample" / "ohlcv.csv",
        DATASETS_DIR / "crypto_24x7_sample" / "universe.csv",
        asset_class=AssetClass.CRYPTO,
        name="crypto_24x7_sample",
    )
    bundle_gen = generate_crypto_24x7_sample(seed=1337)

    assert bundle_disk.checksum == bundle_gen.checksum
    assert bundle_disk.annualization_factor == 365
    assert bundle_disk.n_assets == 8
    assert bundle_disk.n_bars == 730
    assert bundle_disk.delisted_count == 2

    uni = bundle_disk.universe.set_index("asset_id")
    assert uni.loc["LUNA_OLD", "delisting_return"] == pytest.approx(-1.0)
    assert uni.loc["ALT_ILLIQ", "delisting_return"] == pytest.approx(-0.85)

    # Weekend liquidity contraction: Sat/Sun volume significantly lower, spread ~2.5x wider
    btc = bundle_disk.panel["BTC_USDT"]
    is_weekend = btc.index.day_of_week.isin([5, 6])
    wknd_vol = btc.loc[is_weekend, "volume"].mean()
    wkdy_vol = btc.loc[~is_weekend, "volume"].mean()
    assert wknd_vol < wkdy_vol * 0.70

    wknd_spr = btc.loc[is_weekend, "spread_bps"].mean()
    wkdy_spr = btc.loc[~is_weekend, "spread_bps"].mean()
    assert wknd_spr > wkdy_spr * 2.0

    # Zero-volume bars exist
    assert (bundle_disk.ohlcv["volume"] == 0.0).sum() >= 2


def test_parquet_roundtrip_and_loader_error_cases(tmp_path: Path) -> None:
    bundle = generate_crypto_24x7_sample(seed=1337)
    pq_ohlcv = tmp_path / "ohlcv.parquet"
    pq_uni = tmp_path / "universe.parquet"
    bundle.ohlcv.to_parquet(pq_ohlcv, index=False)
    bundle.universe.to_parquet(pq_uni, index=False)

    reloaded = load_dataset(pq_ohlcv, pq_uni, asset_class="crypto")
    assert reloaded.n_assets == bundle.n_assets
    assert reloaded.n_bars == bundle.n_bars

    # Missing required column
    bad_df = bundle.ohlcv.drop(columns=["close"])
    with pytest.raises(DataValidationError, match="Missing required OHLCV columns"):
        load_ohlcv(bad_df, asset_class="crypto")

    # Overlapping recycled symbol rejected
    bad_uni = pd.DataFrame(
        [
            {
                "asset_id": "A1",
                "symbol": "DUP",
                "valid_from": "2023-01-01T00:00:00Z",
                "valid_to": "2023-06-01T00:00:00Z",
            },
            {
                "asset_id": "A2",
                "symbol": "DUP",
                "valid_from": "2023-05-01T00:00:00Z",
                "valid_to": None,
            },
        ]
    )
    sub_ohlcv = bundle.ohlcv[bundle.ohlcv["asset_id"] == "BTC_USDT"].copy()
    sub_ohlcv["asset_id"] = "A1"
    from quantcheck.data.loader import load_universe

    with pytest.raises(DataValidationError, match="Overlapping universe intervals"):
        load_universe(bad_uni, ohlcv=sub_ohlcv, asset_class="crypto")


def test_build_pit_mask_bounds() -> None:
    ts = pd.date_range("2024-01-01", periods=5, freq="D", tz="UTC")
    uni = pd.DataFrame(
        [
            {
                "asset_id": "X",
                "symbol": "X",
                "asset_class": "crypto",
                "valid_from": ts[1],
                "valid_to": ts[3],
                "is_delisted": True,
                "delisting_date": ts[2],
                "delisting_return": -0.5,
                "delisting_reason": "exchange_delist",
            }
        ]
    )
    mask = build_pit_mask(ts, uni)
    assert mask["X"].tolist() == [False, True, True, False, False]
    assert np.issubdtype(mask["X"].dtype, np.bool_)
