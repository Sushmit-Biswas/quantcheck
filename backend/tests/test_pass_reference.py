"""Acceptance test verifying the standalone synthetic PASS reference strategy and dataset."""

from __future__ import annotations

import json
from pathlib import Path

from quantcheck.data import load_dataset
from quantcheck.redteam import run_full_audit

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_synthetic_pass_reference_strategy_earns_pass_verdict_sandboxed() -> None:
    ds_dir = REPO_ROOT / "resources" / "reference" / "pass_regime_dataset"
    strat_path = REPO_ROOT / "resources" / "reference" / "pass_regime_trend.py"

    dataset = load_dataset(
        ohlcv_source=ds_dir / "ohlcv.csv",
        universe_source=ds_dir / "universe.csv",
        asset_class="equities",
        name="pass_regime_dataset",
    )
    code = strat_path.read_text(encoding="utf-8")

    report, markdown, findings = run_full_audit(
        strategy_code=code,
        dataset=dataset,
        strategy_id="pass_regime_trend",
        strategy_name="pass_regime_trend",
        dataset_id="pass_regime_dataset",
        seed=42,
        n_permutations=50,
        n_trials=1,
        run_wfo=True,
        param_grid=None,
        strategy_params={"fast": 10, "slow": 40},
        use_sandbox=True,
        timeout_s=90.0,
    )

    assert report["schema_version"] == "1.0.0"
    assert report["verdict"] == "PASS", f"Unexpected findings: {findings}"
    assert not any(f["severity"] in {"CRITICAL", "HIGH", "MEDIUM"} for f in findings)
    assert not any(f["category"] == "CAUSAL" for f in findings)
    assert report["realistic_metrics"]["ruin"] is False
    assert report["realistic_metrics"]["cagr"] > 0.0
    assert report["realistic_metrics"]["sharpe"] > 1.0
    assert report["realistic_metrics"]["autocorrelation_inflation_flag"] is False
    assert report["survivorship_summary"]["delisted_assets_in_dataset"] >= 1
    assert report["mcpt_summary"]["p_value"] < 0.05
    assert report["dsr_summary"]["verdict"] == "PASS"
    assert "# QuantCheck Adversarial Audit Report" in markdown
    json.dumps(report, allow_nan=False)
