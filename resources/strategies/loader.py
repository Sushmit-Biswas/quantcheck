"""Helper loader for the 18-strategy QuantCheck benchmark suite."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


STRATEGIES_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class StrategyFixture:
    """Loaded benchmark strategy fixture from resources/strategies/manifest.json."""

    name: str
    file: str
    strategy_type: str
    group: str
    description: str
    default_params: dict[str, Any]
    param_grid: dict[str, list[Any]] | None
    n_trials: int
    recommended_dataset: str
    expected_ast_rules: list[str]
    code: str


def load_strategy_manifest(strategies_dir: str | Path | None = None) -> list[StrategyFixture]:
    """Load all 18 strategy fixtures defined in manifest.json."""
    base = Path(strategies_dir) if strategies_dir is not None else STRATEGIES_DIR
    manifest_path = base / "manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    fixtures: list[StrategyFixture] = []
    for entry in data["strategies"]:
        code_path = base / entry["file"]
        code = code_path.read_text(encoding="utf-8")
        fixtures.append(
            StrategyFixture(
                name=str(entry["name"]),
                file=str(entry["file"]),
                strategy_type=str(entry["strategy_type"]),
                group=str(entry["group"]),
                description=str(entry["description"]),
                default_params=dict(entry.get("default_params") or {}),
                param_grid=entry.get("param_grid"),
                n_trials=int(entry.get("n_trials", 1)),
                recommended_dataset=str(entry.get("recommended_dataset", "equities_pit_sample")),
                expected_ast_rules=list(entry.get("expected_ast_rules") or []),
                code=code,
            )
        )
    return fixtures
