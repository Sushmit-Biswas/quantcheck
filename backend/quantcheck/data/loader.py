"""Loaders, validators, and Point-in-Time (PIT) mask builders for QuantCheck datasets."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from quantcheck.data.schemas import AssetClass, DatasetBundle

REQUIRED_OHLCV_COLUMNS = frozenset(
    {"timestamp", "asset_id", "open", "high", "low", "close", "volume"}
)

OHLCV_OUTPUT_COLUMNS = [
    "timestamp",
    "asset_id",
    "symbol",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "adv",
    "spread_bps",
    "maker_fee_bps",
    "taker_fee_bps",
]

UNIVERSE_OUTPUT_COLUMNS = [
    "asset_id",
    "symbol",
    "asset_class",
    "valid_from",
    "valid_to",
    "is_delisted",
    "delisting_date",
    "delisting_return",
    "delisting_reason",
]


class DataValidationError(ValueError):
    """Raised when an OHLCV or PIT universe dataset violates schema constraints."""


def validate_utc_datetime_series(series: pd.Series, column_name: str = "timestamp") -> pd.Series:
    """Coerce a series to UTC tz-aware datetimes and validate Pandas 3.1+ DatetimeTZDtype."""
    try:
        coerced = pd.to_datetime(series, utc=True, errors="raise")
    except Exception as exc:
        raise DataValidationError(
            f"Column '{column_name}' could not be parsed as UTC timestamps: {exc}"
        ) from exc

    if not isinstance(coerced.dtype, pd.DatetimeTZDtype):
        raise DataValidationError(
            f"Column '{column_name}' must have DatetimeTZDtype, got {coerced.dtype!r}."
        )
    if str(coerced.dtype.tz) != "UTC":
        coerced = coerced.dt.tz_convert("UTC")
    return coerced


def _read_table(path: str | Path) -> pd.DataFrame:
    file_path = Path(path)
    if not file_path.exists():
        raise FileNotFoundError(f"Dataset file not found: {file_path}")
    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        try:
            return pd.read_csv(file_path)
        except UnicodeDecodeError as exc:
            raise DataValidationError(f"CSV file is not valid UTF-8: {file_path}") from exc
        except Exception as exc:
            raise DataValidationError(f"Failed to read CSV file {file_path}: {exc}") from exc
    if suffix in {".parquet", ".pq"}:
        try:
            return pd.read_parquet(file_path)
        except Exception as exc:
            raise DataValidationError(f"Failed to read Parquet file {file_path}: {exc}") from exc
    raise DataValidationError(
        f"Unsupported dataset format '{suffix}' for {file_path}; expected .csv or .parquet."
    )


def _coerce_bool_series(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series
    mapping = {
        True: True,
        False: False,
        1: True,
        0: False,
        "true": True,
        "false": False,
        "1": True,
        "0": False,
        "yes": True,
        "no": False,
    }
    result: list[bool] = []
    for val in series.tolist():
        if pd.isna(val):
            result.append(False)
            continue
        key = val.strip().lower() if isinstance(val, str) else val
        if key not in mapping:
            raise DataValidationError(f"Invalid boolean value in 'is_delisted': {val!r}")
        result.append(mapping[key])
    return pd.Series(result, index=series.index, dtype=bool)


def _estimate_causal_adv(df: pd.DataFrame) -> pd.Series:
    """Compute strictly causal trailing 20-bar quote-currency ADV per asset_id."""
    dollar_vol = df["close"].astype(float) * df["volume"].astype(float)
    adv = (
        dollar_vol.groupby(df["asset_id"], sort=False)
        .transform(lambda s: s.shift(1).rolling(window=20, min_periods=1).mean())
        .fillna(0.0)
    )
    return adv.astype("float64")


def _estimate_corwin_schultz_or_floor_spread(df: pd.DataFrame, floor_bps: float) -> pd.Series:
    """Fill missing spread_bps using asset-class floor (with non-negative clamping)."""
    return pd.Series(np.full(len(df), floor_bps, dtype=np.float64), index=df.index)


def load_ohlcv(
    source: str | Path | pd.DataFrame,
    asset_class: AssetClass | str = AssetClass.EQUITIES,
) -> pd.DataFrame:
    """Load and validate an OHLCV dataset from CSV, Parquet, or DataFrame."""
    ac = AssetClass(asset_class) if not isinstance(asset_class, AssetClass) else asset_class
    df = source.copy() if isinstance(source, pd.DataFrame) else _read_table(source)

    if df.empty:
        raise DataValidationError("OHLCV dataset is empty.")

    missing = REQUIRED_OHLCV_COLUMNS - set(df.columns)
    if missing:
        raise DataValidationError(f"Missing required OHLCV columns: {sorted(missing)}")

    df = df.copy()
    df["timestamp"] = validate_utc_datetime_series(df["timestamp"], "timestamp")
    if df["timestamp"].isna().any():
        raise DataValidationError("OHLCV 'timestamp' contains NaT values.")

    df["asset_id"] = df["asset_id"].astype(str).str.strip()
    if (df["asset_id"] == "").any() or df["asset_id"].isna().any():
        raise DataValidationError("OHLCV 'asset_id' contains empty values.")

    if "symbol" not in df.columns:
        df["symbol"] = df["asset_id"]
    else:
        df["symbol"] = df["symbol"].astype(str).str.strip()

    numeric_cols = ["open", "high", "low", "close", "volume"]
    for col in numeric_cols:
        try:
            df[col] = pd.to_numeric(df[col], errors="raise").astype("float64")
        except Exception as exc:
            raise DataValidationError(f"OHLCV column '{col}' must be numeric: {exc}") from exc
        if not np.isfinite(df[col].to_numpy()).all():
            raise DataValidationError(f"OHLCV column '{col}' contains NaN or Inf values.")

    for col in ["open", "high", "low", "close"]:
        if (df[col] <= 0.0).any():
            raise DataValidationError(f"OHLCV column '{col}' must be strictly positive (> 0).")

    if (df["volume"] < 0.0).any():
        raise DataValidationError("OHLCV column 'volume' must be non-negative (>= 0).")

    lo_oc = np.minimum(df["open"].to_numpy(), df["close"].to_numpy())
    hi_oc = np.maximum(df["open"].to_numpy(), df["close"].to_numpy())
    low_arr = df["low"].to_numpy()
    high_arr = df["high"].to_numpy()
    if (low_arr > lo_oc + 1e-12).any() or (high_arr + 1e-12 < hi_oc).any():
        raise DataValidationError(
            "OHLCV bars violate candle geometry: low <= min(open, close) <= max(open, close) <= high."
        )

    # Check strictly ascending timestamp per asset_id (no duplicates or unsorted bars)
    for asset_id, grp in df.groupby("asset_id", sort=False):
        ts = grp["timestamp"]
        if ts.duplicated().any():
            raise DataValidationError(
                f"Duplicate timestamps detected for asset_id '{asset_id}'."
            )
        if not ts.is_monotonic_increasing:
            raise DataValidationError(
                f"Timestamps for asset_id '{asset_id}' must be strictly ascending."
            )

    df = df.sort_values(["asset_id", "timestamp"], kind="mergesort").reset_index(drop=True)

    if "adv" not in df.columns:
        df["adv"] = _estimate_causal_adv(df)
    else:
        df["adv"] = pd.to_numeric(df["adv"], errors="raise").astype("float64")
        if not np.isfinite(df["adv"].to_numpy()).all() or (df["adv"] < 0.0).any():
            raise DataValidationError("OHLCV column 'adv' must be finite and >= 0.")

    if "spread_bps" not in df.columns:
        df["spread_bps"] = _estimate_corwin_schultz_or_floor_spread(df, ac.default_spread_bps)
    else:
        df["spread_bps"] = pd.to_numeric(df["spread_bps"], errors="raise").astype("float64")
        if not np.isfinite(df["spread_bps"].to_numpy()).all() or (df["spread_bps"] < 0.0).any():
            raise DataValidationError("OHLCV column 'spread_bps' must be finite and >= 0.")

    if "maker_fee_bps" not in df.columns:
        df["maker_fee_bps"] = float(ac.default_maker_fee_bps)
    else:
        df["maker_fee_bps"] = (
            pd.to_numeric(df["maker_fee_bps"], errors="raise")
            .fillna(ac.default_maker_fee_bps)
            .astype("float64")
        )

    if "taker_fee_bps" not in df.columns:
        df["taker_fee_bps"] = float(ac.default_taker_fee_bps)
    else:
        df["taker_fee_bps"] = (
            pd.to_numeric(df["taker_fee_bps"], errors="raise")
            .fillna(ac.default_taker_fee_bps)
            .astype("float64")
        )

    return df[OHLCV_OUTPUT_COLUMNS]


def load_universe(
    source: str | Path | pd.DataFrame | None,
    ohlcv: pd.DataFrame,
    asset_class: AssetClass | str = AssetClass.EQUITIES,
) -> pd.DataFrame:
    """Load and validate PIT universe intervals, or synthesize active intervals from OHLCV."""
    ac = AssetClass(asset_class) if not isinstance(asset_class, AssetClass) else asset_class

    if source is None:
        rows = []
        for asset_id, grp in ohlcv.groupby("asset_id", sort=True):
            rows.append(
                {
                    "asset_id": str(asset_id),
                    "symbol": str(grp["symbol"].iloc[0]),
                    "asset_class": ac.value,
                    "valid_from": grp["timestamp"].min(),
                    "valid_to": pd.NaT,
                    "is_delisted": False,
                    "delisting_date": pd.NaT,
                    "delisting_return": np.nan,
                    "delisting_reason": "active",
                }
            )
        uni = pd.DataFrame(rows)
        uni["valid_from"] = validate_utc_datetime_series(uni["valid_from"], "valid_from")
        uni["valid_to"] = pd.to_datetime(uni["valid_to"], utc=True)
        uni["delisting_date"] = pd.to_datetime(uni["delisting_date"], utc=True)
        return uni[UNIVERSE_OUTPUT_COLUMNS]

    uni = source.copy() if isinstance(source, pd.DataFrame) else _read_table(source)
    if uni.empty:
        raise DataValidationError("Universe table is empty.")

    required_uni = {"asset_id", "symbol", "valid_from"}
    missing = required_uni - set(uni.columns)
    if missing:
        raise DataValidationError(f"Missing required universe columns: {sorted(missing)}")

    uni = uni.copy()
    uni["asset_id"] = uni["asset_id"].astype(str).str.strip()
    uni["symbol"] = uni["symbol"].astype(str).str.strip()
    if uni["asset_id"].duplicated().any():
        dups = uni.loc[uni["asset_id"].duplicated(), "asset_id"].tolist()
        raise DataValidationError(f"Duplicate asset_id entries in universe: {dups}")

    if "asset_class" not in uni.columns:
        uni["asset_class"] = ac.value
    else:
        uni["asset_class"] = uni["asset_class"].astype(str).str.strip().str.lower()

    uni["valid_from"] = validate_utc_datetime_series(uni["valid_from"], "valid_from")
    if uni["valid_from"].isna().any():
        raise DataValidationError("Universe 'valid_from' contains missing values.")

    if "valid_to" not in uni.columns:
        uni["valid_to"] = pd.NaT
    else:
        uni["valid_to"] = pd.to_datetime(uni["valid_to"], utc=True, errors="raise")

    if "is_delisted" not in uni.columns:
        uni["is_delisted"] = False
    else:
        uni["is_delisted"] = _coerce_bool_series(uni["is_delisted"])

    if "delisting_date" not in uni.columns:
        uni["delisting_date"] = pd.NaT
    else:
        uni["delisting_date"] = pd.to_datetime(uni["delisting_date"], utc=True, errors="raise")

    if "delisting_return" not in uni.columns:
        uni["delisting_return"] = np.nan
    else:
        uni["delisting_return"] = pd.to_numeric(uni["delisting_return"], errors="raise").astype(
            "float64"
        )

    if "delisting_reason" not in uni.columns:
        uni["delisting_reason"] = np.where(uni["is_delisted"], "exchange_delist", "active")
    else:
        uni["delisting_reason"] = uni["delisting_reason"].fillna("active").astype(str)

    # Validate valid_to > valid_from
    has_end = uni["valid_to"].notna()
    if (uni.loc[has_end, "valid_to"] <= uni.loc[has_end, "valid_from"]).any():
        raise DataValidationError("Universe intervals must satisfy valid_to > valid_from.")

    # Validate delisting_return for delisted assets
    delisted_rows = uni[uni["is_delisted"]]
    if not delisted_rows.empty:
        if delisted_rows["delisting_return"].isna().any():
            bad_ids = delisted_rows.loc[
                delisted_rows["delisting_return"].isna(), "asset_id"
            ].tolist()
            raise DataValidationError(
                f"Delisted assets missing delisting_return: {bad_ids}"
            )
        if (delisted_rows["delisting_return"] < -1.0).any():
            raise DataValidationError("delisting_return cannot be < -1.0.")

    # Validate non-overlapping intervals when a symbol is reused across distinct asset_ids
    for symbol, grp in uni.groupby("symbol", sort=False):
        if len(grp) <= 1:
            continue
        sorted_grp = grp.sort_values("valid_from")
        prev_end: pd.Timestamp | None = None
        for _, row in sorted_grp.iterrows():
            start = row["valid_from"]
            if prev_end is None:
                prev_end = row["valid_to"]
                continue
            if pd.isna(prev_end) or start < prev_end:
                raise DataValidationError(
                    f"Overlapping universe intervals for recycled symbol '{symbol}'."
                )
            prev_end = row["valid_to"]

    # Ensure every OHLCV asset_id exists in universe
    ohlcv_assets = set(ohlcv["asset_id"].unique())
    uni_assets = set(uni["asset_id"].unique())
    missing_assets = ohlcv_assets - uni_assets
    if missing_assets:
        raise DataValidationError(
            f"OHLCV contains asset_ids absent from universe table: {sorted(missing_assets)}"
        )

    return uni.sort_values("asset_id").reset_index(drop=True)[UNIVERSE_OUTPUT_COLUMNS]


def build_pit_mask(timestamps: Iterable[pd.Timestamp] | pd.DatetimeIndex, universe: pd.DataFrame) -> pd.DataFrame:
    """Build Point-in-Time eligibility matrix M_{i,t} = I(valid_from_i <= t < valid_to_i)."""
    ts_index = pd.DatetimeIndex(timestamps)
    if ts_index.tz is None:
        ts_index = ts_index.tz_localize("UTC")
    else:
        ts_index = ts_index.tz_convert("UTC")

    mask_data: dict[str, np.ndarray] = {}
    for row in universe.itertuples(index=False):
        start = pd.Timestamp(row.valid_from)
        if start.tzinfo is None:
            start = start.tz_localize("UTC")
        else:
            start = start.tz_convert("UTC")

        if pd.isna(row.valid_to):
            cond = ts_index >= start
        else:
            end = pd.Timestamp(row.valid_to)
            if end.tzinfo is None:
                end = end.tz_localize("UTC")
            else:
                end = end.tz_convert("UTC")
            cond = (ts_index >= start) & (ts_index < end)
        mask_data[str(row.asset_id)] = np.asarray(cond, dtype=bool)

    return pd.DataFrame(mask_data, index=ts_index)


def compute_dataset_checksum(ohlcv: pd.DataFrame, universe: pd.DataFrame) -> str:
    """Compute a deterministic SHA-256 checksum over canonical OHLCV and universe CSV bytes."""
    hasher = hashlib.sha256()
    hasher.update(ohlcv.to_csv(index=False).encode("utf-8"))
    hasher.update(b"\n--UNIVERSE--\n")
    hasher.update(universe.to_csv(index=False).encode("utf-8"))
    return hasher.hexdigest()


def build_asset_panel(ohlcv: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Convert flat OHLCV table into per-asset DataFrames indexed by UTC timestamp."""
    panel: dict[str, pd.DataFrame] = {}
    cols = [
        "symbol",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "adv",
        "spread_bps",
        "maker_fee_bps",
        "taker_fee_bps",
    ]
    for asset_id, grp in ohlcv.groupby("asset_id", sort=True):
        asset_df = grp.set_index("timestamp")[cols].copy()
        asset_df.index.name = "timestamp"
        panel[str(asset_id)] = asset_df
    return panel


def load_dataset(
    ohlcv_source: str | Path | pd.DataFrame,
    universe_source: str | Path | pd.DataFrame | None = None,
    asset_class: AssetClass | str = AssetClass.EQUITIES,
    name: str | None = None,
) -> DatasetBundle:
    """Load, validate, and assemble a complete DatasetBundle with PIT mask and panel."""
    ac = AssetClass(asset_class) if not isinstance(asset_class, AssetClass) else asset_class
    ohlcv = load_ohlcv(ohlcv_source, asset_class=ac)
    universe = load_universe(universe_source, ohlcv=ohlcv, asset_class=ac)
    ts_grid = pd.DatetimeIndex(sorted(ohlcv["timestamp"].unique()), name="timestamp")
    pit_mask = build_pit_mask(ts_grid, universe)
    panel = build_asset_panel(ohlcv)
    checksum = compute_dataset_checksum(ohlcv, universe)
    dataset_name = name or (
        Path(ohlcv_source).parent.name
        if isinstance(ohlcv_source, (str, Path))
        else f"{ac.value}_dataset"
    )
    return DatasetBundle(
        name=dataset_name,
        asset_class=ac,
        ohlcv=ohlcv,
        universe=universe,
        pit_mask=pit_mask,
        panel=panel,
        annualization_factor=ac.annualization_factor,
        checksum=checksum,
    )
