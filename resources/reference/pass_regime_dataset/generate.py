"""Deterministic generator for QuantCheck's synthetic PASS reference dataset.

Kept strictly separate from the 18-strategy benchmark datasets so published
benchmark metrics remain unchanged. Models 6 deep large-cap equities over 3 years
(756 UTC daily bars):
  - 5 surviving assets following persistent Markov bull/bear drift regimes.
  - 1 delisted asset (EQ_DLST) that enters a clear bear regime well before its
    terminal delisting event (delisting_return = -0.30), testing Point-in-Time
    survivorship logic honestly while allowing a causal trend filter to exit
    into cash prior to delisting.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def generate_pass_regime_dataset(
    output_dir: Path | None = None,
    seed: int = 2027,
    n_bars: int = 1512,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate deterministic OHLCV and PIT universe DataFrames."""
    rng = np.random.default_rng(np.random.SeedSequence(seed))
    timestamps = pd.bdate_range("2020-01-02", periods=n_bars, tz="UTC")

    assets = [
        ("EQ_ALP", "ALP", 100.0, 1.2e8, 2.0, False, None, None),
        ("EQ_BET", "BET", 85.0, 9.5e7, 2.5, False, None, None),
        ("EQ_GAM", "GAM", 140.0, 1.5e8, 2.0, False, None, None),
        ("EQ_DEL", "DEL", 60.0, 8.0e7, 3.0, False, None, None),
        ("EQ_EPS", "EPS", 110.0, 1.1e8, 2.5, False, None, None),
        ("EQ_ZET", "ZET", 95.0, 1.3e8, 2.0, False, None, None),
        ("EQ_ETA", "ETA", 125.0, 1.4e8, 2.0, False, None, None),
        ("EQ_THE", "THE", 75.0, 9.0e7, 2.5, False, None, None),
        ("EQ_IOT", "IOT", 130.0, 1.2e8, 2.0, False, None, None),
        ("EQ_DLST", "DLST", 50.0, 7.0e7, 3.0, True, 900, -0.30),
    ]

    ohlcv_rows: list[dict[str, object]] = []
    uni_rows: list[dict[str, object]] = []

    cycle = 140
    for asset_id, symbol, p0, base_adv, spread_bps, is_delisted, dlist_idx, dlist_ret in assets:
        end_idx = int(dlist_idx) if (is_delisted and dlist_idx is not None) else n_bars
        valid_from = timestamps[0]
        valid_to = timestamps[end_idx] if end_idx < n_bars else pd.NaT

        # Stationary alternating bull/bear regimes (70 business days each) so IS and OOS
        # windows share comparable trend regimes while avoiding return-clustering inflation.
        phase = int(rng.integers(0, cycle))
        log_rets = np.empty(end_idx, dtype=np.float64)
        for t in range(end_idx):
            if is_delisted and dlist_idx is not None and t >= dlist_idx - 120:
                regime = -1
            else:
                regime = 1 if ((t + phase) % cycle) < (cycle // 2) else -1

            mu = 0.0017 if regime > 0 else -0.0017
            sigma = 0.0115
            log_rets[t] = float(rng.normal(mu, sigma))

        closes = np.empty(end_idx, dtype=np.float64)
        opens = np.empty(end_idx, dtype=np.float64)
        highs = np.empty(end_idx, dtype=np.float64)
        lows = np.empty(end_idx, dtype=np.float64)

        prev_close = float(p0)
        for t in range(end_idx):
            gap = float(rng.normal(0.0, 0.0012))
            open_px = max(0.5, prev_close * float(np.exp(gap)))
            close_px = max(0.5, prev_close * float(np.exp(log_rets[t])))
            intraday_up = abs(float(rng.normal(0.0, 0.0045)))
            intraday_dn = abs(float(rng.normal(0.0, 0.0045)))
            high_px = max(open_px, close_px) * (1.0 + intraday_up)
            low_px = max(0.25, min(open_px, close_px) * (1.0 - intraday_dn))

            opens[t] = open_px
            closes[t] = close_px
            highs[t] = high_px
            lows[t] = low_px
            prev_close = close_px

        for t in range(end_idx):
            adv_t = float(base_adv * rng.uniform(0.85, 1.15))
            vol_t = float(adv_t / closes[t])
            ohlcv_rows.append(
                {
                    "timestamp": timestamps[t].isoformat(),
                    "asset_id": asset_id,
                    "symbol": symbol,
                    "open": round(float(opens[t]), 6),
                    "high": round(float(highs[t]), 6),
                    "low": round(float(lows[t]), 6),
                    "close": round(float(closes[t]), 6),
                    "volume": round(vol_t, 2),
                    "adv": round(adv_t, 2),
                    "spread_bps": float(spread_bps),
                    "maker_fee_bps": 0.0,
                    "taker_fee_bps": 1.0,
                }
            )

        uni_rows.append(
            {
                "asset_id": asset_id,
                "symbol": symbol,
                "valid_from": valid_from.isoformat(),
                "valid_to": valid_to.isoformat() if pd.notna(valid_to) else "",
                "is_delisted": bool(is_delisted),
                "delisting_date": timestamps[end_idx - 1].isoformat() if is_delisted else "",
                "delisting_return": float(dlist_ret) if dlist_ret is not None else "",
                "delisting_reason": "bankruptcy_liquidation" if is_delisted else "",
            }
        )

    ohlcv_df = pd.DataFrame(ohlcv_rows)
    uni_df = pd.DataFrame(uni_rows)

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)
        ohlcv_df.to_csv(output_dir / "ohlcv.csv", index=False)
        uni_df.to_csv(output_dir / "universe.csv", index=False)

    return ohlcv_df, uni_df


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    ohlcv, uni = generate_pass_regime_dataset(output_dir=here)
    print(f"Generated pass_regime_dataset: {len(ohlcv)} bars, {len(uni)} assets")
