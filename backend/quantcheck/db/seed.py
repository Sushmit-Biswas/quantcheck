"""Idempotent startup database seeding for built-in datasets and 18 benchmark strategies."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from quantcheck.config import get_settings
from quantcheck.data.loader import load_dataset
from quantcheck.data.schemas import AssetClass
from quantcheck.db.models import Dataset, Strategy

BUILTIN_DATASETS: tuple[dict[str, str], ...] = (
    {
        "name": "equities_pit_sample",
        "asset_class": AssetClass.EQUITIES.value,
        "file_path": "datasets/equities_pit_sample/ohlcv.csv",
        "universe_path": "datasets/equities_pit_sample/universe.csv",
    },
    {
        "name": "crypto_24x7_sample",
        "asset_class": AssetClass.CRYPTO.value,
        "file_path": "datasets/crypto_24x7_sample/ohlcv.csv",
        "universe_path": "datasets/crypto_24x7_sample/universe.csv",
    },
)


def load_strategy_manifest_entries(resources_dir: Path | None = None) -> list[dict[str, Any]]:
    """Read strategy definitions from resources/strategies/manifest.json."""
    res_root = Path(resources_dir) if resources_dir is not None else get_settings().resources_path
    strategies_dir = res_root / "strategies"
    manifest_path = strategies_dir / "manifest.json"
    if not manifest_path.exists():
        return []
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries: list[dict[str, Any]] = []
    for raw in payload.get("strategies", []):
        code_file = strategies_dir / str(raw["file"])
        code = code_file.read_text(encoding="utf-8")
        entries.append(
            {
                "name": str(raw["name"]),
                "file": str(raw["file"]),
                "strategy_type": str(raw["strategy_type"]),
                "group": str(raw.get("group", "")),
                "description": str(raw.get("description", "")),
                "default_params": dict(raw.get("default_params") or {}),
                "param_grid": raw.get("param_grid"),
                "n_trials": int(raw.get("n_trials", 1)),
                "recommended_dataset": str(raw.get("recommended_dataset", "equities_pit_sample")),
                "expected_ast_rules": list(raw.get("expected_ast_rules") or []),
                "code": code,
            }
        )
    return entries


def seed_builtin_data(db: Session, resources_dir: Path | None = None) -> dict[str, int]:
    """Seed built-in datasets and 18 manifest strategies idempotently."""
    res_root = Path(resources_dir) if resources_dir is not None else get_settings().resources_path
    datasets_inserted = 0
    strategies_inserted = 0

    # 1. Built-in datasets
    existing_datasets = set(db.scalars(select(Dataset.name)).all())
    for spec in BUILTIN_DATASETS:
        if spec["name"] in existing_datasets:
            continue
        ohlcv_abs = res_root / spec["file_path"]
        uni_abs = res_root / spec["universe_path"]
        if not ohlcv_abs.exists():
            continue
        bundle = load_dataset(
            ohlcv_source=ohlcv_abs,
            universe_source=uni_abs if uni_abs.exists() else None,
            asset_class=spec["asset_class"],
            name=spec["name"],
        )
        ts = bundle.timestamps
        date_start = ts[0].date().isoformat() if len(ts) > 0 else ""
        date_end = ts[-1].date().isoformat() if len(ts) > 0 else ""
        db.add(
            Dataset(
                name=spec["name"],
                asset_class=bundle.asset_class.value,
                annualization_factor=int(bundle.annualization_factor),
                file_path=spec["file_path"],
                universe_path=spec["universe_path"] if uni_abs.exists() else None,
                n_assets=int(bundle.n_assets),
                n_bars=int(bundle.n_bars),
                delisted_count=int(bundle.delisted_count),
                date_start=date_start,
                date_end=date_end,
                sha256=bundle.checksum,
            )
        )
        datasets_inserted += 1

    # 2. Built-in 18 strategies
    existing_strategies = set(db.scalars(select(Strategy.name)).all())
    for entry in load_strategy_manifest_entries(res_root):
        if entry["name"] in existing_strategies:
            continue
        code = entry["code"]
        code_sha256 = hashlib.sha256(code.encode("utf-8")).hexdigest()
        db.add(
            Strategy(
                name=entry["name"],
                description=entry["description"],
                code=code,
                code_sha256=code_sha256,
                strategy_type=entry["strategy_type"],
                default_params=entry["default_params"],
            )
        )
        strategies_inserted += 1

    if datasets_inserted > 0 or strategies_inserted > 0:
        db.commit()

    return {
        "datasets_inserted": datasets_inserted,
        "strategies_inserted": strategies_inserted,
    }
