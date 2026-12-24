"""Offline adapters converting public archive CSVs (Yahoo/Stooq/Binance) to QuantCheck PIT format."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd

from quantcheck.data.loader import (
    OHLCV_OUTPUT_COLUMNS,
    UNIVERSE_OUTPUT_COLUMNS,
    DataValidationError,
    load_dataset,
)
from quantcheck.data.schemas import AssetClass, DatasetBundle

ArchiveFormat = Literal["yahoo", "stooq", "binance"]

_BINANCE_COLUMNS = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_asset_volume",
    "number_of_trades",
    "taker_buy_base_volume",
    "taker_buy_quote_volume",
    "ignore",
]


@dataclass(frozen=True)
class ArchiveInput:
    """Single-asset archive CSV input paired with optional PIT delisting metadata."""

    symbol: str
    path: Path
    asset_id: str | None = None
    is_delisted: bool = False
    delisting_return: float | None = None
    delisting_reason: str = ""


def _parse_archive_df(path: Path, fmt: ArchiveFormat, *, use_adj_close: bool = True) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Archive CSV not found: {path}")

    if fmt == "binance":
        raw = pd.read_csv(path, header=None)
        if raw.empty:
            raise DataValidationError(f"Archive CSV is empty: {path}")
        # Allow optional header row in exported Binance kline archives
        first_cell = str(raw.iloc[0, 0]).strip().lower()
        if "open_time" in first_cell or "timestamp" in first_cell:
            raw = pd.read_csv(path)
            raw.columns = [str(c).strip().lower() for c in raw.columns]
            ts_col = "open_time" if "open_time" in raw.columns else "timestamp"
            ts_raw = raw[ts_col]
        else:
            n_cols = min(len(raw.columns), len(_BINANCE_COLUMNS))
            raw = raw.iloc[:, :n_cols].copy()
            raw.columns = _BINANCE_COLUMNS[:n_cols]
            ts_raw = raw["open_time"]

        if pd.api.types.is_numeric_dtype(ts_raw):
            max_val = float(pd.to_numeric(ts_raw, errors="coerce").dropna().max())
            unit = "us" if max_val > 1e14 else ("ms" if max_val > 1e11 else "s")
            timestamps = pd.to_datetime(ts_raw, unit=unit, utc=True, errors="raise")
        else:
            timestamps = pd.to_datetime(ts_raw, utc=True, format="ISO8601", errors="raise")

        out = pd.DataFrame(
            {
                "timestamp": timestamps,
                "open": pd.to_numeric(raw["open"], errors="raise").astype(np.float64),
                "high": pd.to_numeric(raw["high"], errors="raise").astype(np.float64),
                "low": pd.to_numeric(raw["low"], errors="raise").astype(np.float64),
                "close": pd.to_numeric(raw["close"], errors="raise").astype(np.float64),
                "volume": pd.to_numeric(raw["volume"], errors="raise").astype(np.float64),
            }
        )
        return out

    # Yahoo / Stooq standard OHLCV exports
    raw = pd.read_csv(path)
    if raw.empty:
        raise DataValidationError(f"Archive CSV is empty: {path}")
    raw.columns = [str(c).strip().lower() for c in raw.columns]
    date_col = "date" if "date" in raw.columns else ("timestamp" if "timestamp" in raw.columns else None)
    if date_col is None:
        raise DataValidationError(f"Expected 'Date' or 'timestamp' column in {path}.")
    for col in ("open", "high", "low", "close"):
        if col not in raw.columns:
            raise DataValidationError(f"Missing required column '{col}' in {path}.")

    timestamps = pd.to_datetime(raw[date_col], utc=True, errors="raise")
    opens = pd.to_numeric(raw["open"], errors="raise").astype(np.float64)
    highs = pd.to_numeric(raw["high"], errors="raise").astype(np.float64)
    lows = pd.to_numeric(raw["low"], errors="raise").astype(np.float64)
    closes = pd.to_numeric(raw["close"], errors="raise").astype(np.float64)
    volumes = (
        pd.to_numeric(raw["volume"], errors="coerce").fillna(0.0).astype(np.float64)
        if "volume" in raw.columns
        else pd.Series(0.0, index=raw.index, dtype=np.float64)
    )

    if fmt == "yahoo" and use_adj_close and "adj close" in raw.columns:
        adj = pd.to_numeric(raw["adj close"], errors="coerce").astype(np.float64)
        factor = np.where((closes > 0.0) & np.isfinite(adj), adj / closes, 1.0)
        opens = opens * factor
        highs = highs * factor
        lows = lows * factor
        closes = closes * factor

    # Guard against tiny floating-point rounding drift breaking OHLC monotonicity
    highs = np.maximum(highs, np.maximum(opens, closes))
    lows = np.minimum(lows, np.minimum(opens, closes))

    return pd.DataFrame(
        {
            "timestamp": timestamps,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": closes,
            "volume": np.maximum(volumes, 0.0),
        }
    )


def convert_archives_to_quantcheck(
    inputs: list[ArchiveInput],
    *,
    fmt: ArchiveFormat,
    asset_class: AssetClass | str,
    output_dir: Path | None = None,
    dataset_name: str = "imported_dataset",
    adv_window: int = 20,
    spread_bps: float | None = None,
    use_adj_close: bool = True,
) -> DatasetBundle:
    """Convert one or more archive CSV files into a validated QuantCheck DatasetBundle."""
    if not inputs:
        raise DataValidationError("At least one ArchiveInput file is required.")
    ac = AssetClass(asset_class)
    eff_spread = (2.0 if ac == AssetClass.EQUITIES else 5.0) if spread_bps is None else float(spread_bps)
    maker_fee = ac.default_maker_fee_bps
    taker_fee = ac.default_taker_fee_bps

    ohlcv_frames: list[pd.DataFrame] = []
    uni_rows: list[dict[str, object]] = []

    for item in inputs:
        sym = item.symbol.strip().upper()
        aid = (item.asset_id or f"{ac.value[:2].upper()}_{sym}").strip()
        df = _parse_archive_df(item.path, fmt, use_adj_close=use_adj_close)
        df = df.dropna(subset=["timestamp", "open", "high", "low", "close"]).copy()
        df = df.sort_values("timestamp").drop_duplicates(subset=["timestamp"], keep="last").reset_index(drop=True)
        if df.empty:
            raise DataValidationError(f"No valid bars parsed for {sym} from {item.path}.")

        dollar_vol = (df["close"] * df["volume"]).clip(lower=0.0)
        # Strictly causal rolling dollar ADV (no future leakage).
        adv = dollar_vol.rolling(window=max(1, int(adv_window)), min_periods=1).mean()

        df["asset_id"] = aid
        df["symbol"] = sym
        df["adv"] = adv.round(2)
        df["spread_bps"] = float(eff_spread)
        df["maker_fee_bps"] = float(maker_fee)
        df["taker_fee_bps"] = float(taker_fee)
        df["timestamp"] = df["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        ohlcv_frames.append(df[OHLCV_OUTPUT_COLUMNS])

        ts_utc = pd.to_datetime(df["timestamp"], utc=True)
        valid_from = ts_utc.iloc[0].isoformat()
        valid_to = (ts_utc.iloc[-1] + pd.Timedelta(days=1)).isoformat() if item.is_delisted else ""
        uni_rows.append(
            {
                "asset_id": aid,
                "symbol": sym,
                "asset_class": ac.value,
                "valid_from": valid_from,
                "valid_to": valid_to,
                "is_delisted": bool(item.is_delisted),
                "delisting_date": ts_utc.iloc[-1].isoformat() if item.is_delisted else "",
                "delisting_return": float(item.delisting_return) if item.delisting_return is not None else "",
                "delisting_reason": item.delisting_reason if item.is_delisted else "",
            }
        )

    full_ohlcv = pd.concat(ohlcv_frames, ignore_index=True)
    full_uni = pd.DataFrame(uni_rows)[UNIVERSE_OUTPUT_COLUMNS]

    if output_dir is not None:
        out_root = Path(output_dir)
        out_root.mkdir(parents=True, exist_ok=True)
        ohlcv_path = out_root / "ohlcv.csv"
        uni_path = out_root / "universe.csv"
        full_ohlcv.to_csv(ohlcv_path, index=False)
        full_uni.to_csv(uni_path, index=False)
        return load_dataset(ohlcv_path, uni_path, asset_class=ac, name=dataset_name)

    return load_dataset(full_ohlcv, full_uni, asset_class=ac, name=dataset_name)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Convert public Yahoo/Stooq/Binance OHLCV CSV archives into QuantCheck PIT format."
    )
    parser.add_argument("--format", choices=["yahoo", "stooq", "binance"], required=True)
    parser.add_argument("--asset-class", choices=["equities", "crypto"], required=True)
    parser.add_argument(
        "--input",
        action="append",
        required=True,
        help="Mapping SYMBOL=path/to/archive.csv (repeatable)",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--name", default="imported_dataset")
    parser.add_argument("--adv-window", type=int, default=20)
    parser.add_argument("--spread-bps", type=float, default=None)
    parser.add_argument("--raw-close", action="store_true", help="Disable Yahoo Adj Close rescaling")
    args = parser.parse_args(argv)

    archive_inputs: list[ArchiveInput] = []
    for spec in args.input:
        if "=" not in spec:
            raise SystemExit(f"Invalid --input '{spec}'; expected SYMBOL=path/to/file.csv")
        sym, file_str = spec.split("=", 1)
        archive_inputs.append(ArchiveInput(symbol=sym, path=Path(file_str)))

    bundle = convert_archives_to_quantcheck(
        archive_inputs,
        fmt=args.format,
        asset_class=args.asset_class,
        output_dir=args.output_dir,
        dataset_name=args.name,
        adv_window=args.adv_window,
        spread_bps=args.spread_bps,
        use_adj_close=not args.raw_close,
    )
    print(
        f"Imported '{bundle.name}': {bundle.n_assets} asset(s), {bundle.n_bars} bars -> {args.output_dir}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
