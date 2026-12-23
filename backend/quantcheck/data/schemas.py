"""Data contracts and schemas for QuantCheck OHLCV & Point-in-Time (PIT) datasets."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class AssetClass(StrEnum):
    """Supported asset classes and their annualization conventions."""

    EQUITIES = "equities"
    CRYPTO = "crypto"

    @property
    def annualization_factor(self) -> int:
        return 252 if self == AssetClass.EQUITIES else 365

    @property
    def default_maker_fee_bps(self) -> float:
        return 0.0 if self == AssetClass.EQUITIES else 2.0

    @property
    def default_taker_fee_bps(self) -> float:
        return 1.0 if self == AssetClass.EQUITIES else 6.0

    @property
    def default_spread_bps(self) -> float:
        return 2.0 if self == AssetClass.EQUITIES else 5.0


def annualization_for_asset_class(asset_class: AssetClass | str) -> int:
    """Return canonical annualization factor (252 equities, 365 crypto)."""
    ac = AssetClass(asset_class) if not isinstance(asset_class, AssetClass) else asset_class
    return ac.annualization_factor


def _ensure_utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class OHLCVBar(BaseModel):
    """Single validated OHLCV bar record."""

    model_config = ConfigDict(frozen=True)

    timestamp: datetime
    asset_id: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    open: float = Field(gt=0.0)
    high: float = Field(gt=0.0)
    low: float = Field(gt=0.0)
    close: float = Field(gt=0.0)
    volume: float = Field(ge=0.0)
    adv: float = Field(ge=0.0)
    spread_bps: float = Field(ge=0.0)
    maker_fee_bps: float | None = Field(default=None, ge=0.0)
    taker_fee_bps: float | None = Field(default=None, ge=0.0)

    @field_validator("timestamp")
    @classmethod
    def _coerce_utc(cls, v: datetime) -> datetime:
        return _ensure_utc_datetime(v)

    @model_validator(mode="after")
    def _validate_ohlc_geometry(self) -> OHLCVBar:
        lo_oc = min(self.open, self.close)
        hi_oc = max(self.open, self.close)
        if self.low > lo_oc + 1e-12 or self.high + 1e-12 < hi_oc:
            raise ValueError(
                f"Invalid OHLC geometry at {self.timestamp} for {self.asset_id}: "
                f"low={self.low}, open={self.open}, close={self.close}, high={self.high}"
            )
        return self


class UniverseInterval(BaseModel):
    """Point-in-time universe membership and delisting metadata for one asset entity."""

    model_config = ConfigDict(frozen=True)

    asset_id: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    asset_class: AssetClass
    valid_from: datetime
    valid_to: datetime | None = None
    is_delisted: bool = False
    delisting_date: datetime | None = None
    delisting_return: float | None = Field(default=None, ge=-1.0)
    delisting_reason: str | None = "active"

    @field_validator("valid_from", "valid_to", "delisting_date")
    @classmethod
    def _coerce_optional_utc(cls, v: datetime | None) -> datetime | None:
        if v is None:
            return None
        return _ensure_utc_datetime(v)

    @model_validator(mode="after")
    def _validate_interval(self) -> UniverseInterval:
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError(
                f"UniverseInterval for {self.asset_id}: valid_to ({self.valid_to}) "
                f"must be strictly after valid_from ({self.valid_from})."
            )
        if self.is_delisted and self.delisting_return is None:
            raise ValueError(
                f"UniverseInterval for delisted asset {self.asset_id} must specify delisting_return."
            )
        return self


@dataclass
class DatasetBundle:
    """Validated multi-asset OHLCV + PIT universe dataset container."""

    name: str
    asset_class: AssetClass
    ohlcv: pd.DataFrame
    universe: pd.DataFrame
    pit_mask: pd.DataFrame
    panel: dict[str, pd.DataFrame]
    annualization_factor: int
    checksum: str
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def timestamps(self) -> pd.DatetimeIndex:
        return pd.DatetimeIndex(self.pit_mask.index)

    @property
    def n_assets(self) -> int:
        return int(self.universe["asset_id"].nunique())

    @property
    def n_bars(self) -> int:
        return int(len(self.pit_mask.index))

    @property
    def delisted_count(self) -> int:
        return int(self.universe["is_delisted"].astype(bool).sum())

    def delisted_assets(self) -> list[str]:
        mask = self.universe["is_delisted"].astype(bool)
        return self.universe.loc[mask, "asset_id"].astype(str).tolist()

    def survivor_assets(self) -> list[str]:
        mask = ~self.universe["is_delisted"].astype(bool)
        return self.universe.loc[mask, "asset_id"].astype(str).tolist()

    def get_asset_panel(self, survivor_only: bool = False) -> dict[str, pd.DataFrame]:
        """Return per-asset OHLCV DataFrames indexed by UTC timestamp."""
        if not survivor_only:
            return {aid: df.copy() for aid, df in self.panel.items()}
        survivors = set(self.survivor_assets())
        return {aid: df.copy() for aid, df in self.panel.items() if aid in survivors}

    def universe_records(self) -> list[UniverseInterval]:
        """Return typed UniverseInterval records."""
        records: list[UniverseInterval] = []
        for row in self.universe.to_dict(orient="records"):
            valid_to = None if pd.isna(row.get("valid_to")) else row["valid_to"].to_pydatetime()
            delist_dt = (
                None
                if pd.isna(row.get("delisting_date"))
                else row["delisting_date"].to_pydatetime()
            )
            delist_ret = (
                None if pd.isna(row.get("delisting_return")) else float(row["delisting_return"])
            )
            reason = None if pd.isna(row.get("delisting_reason")) else str(row["delisting_reason"])
            records.append(
                UniverseInterval(
                    asset_id=str(row["asset_id"]),
                    symbol=str(row["symbol"]),
                    asset_class=AssetClass(row["asset_class"]),
                    valid_from=row["valid_from"].to_pydatetime(),
                    valid_to=valid_to,
                    is_delisted=bool(row["is_delisted"]),
                    delisting_date=delist_dt,
                    delisting_return=delist_ret,
                    delisting_reason=reason,
                )
            )
        return records
