"""M3 unit & CLI tests for the 18-strategy QuantCheck benchmark suite."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pandas as pd

from quantcheck.benchmark.runner import main as benchmark_cli_main
from quantcheck.benchmark.runner import run_benchmark_suite


def _build_strided_resources(tmp_path: Path, eq_stride: int = 8, cr_stride: int = 5) -> Path:
    """Create a full-span, all-asset strided copy of resources/ for fast end-to-end testing."""
    repo_root = Path(__file__).resolve().parents[2]
    src_resources = repo_root / "resources"
    dest = tmp_path / "resources"
    shutil.copytree(src_resources / "strategies", dest / "strategies")
    (dest / "reports").mkdir(parents=True, exist_ok=True)

    for name, stride in (("equities_pit_sample", eq_stride), ("crypto_24x7_sample", cr_stride)):
        src_dir = src_resources / "datasets" / name
        dst_dir = dest / "datasets" / name
        dst_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_dir / "universe.csv", dst_dir / "universe.csv")

        df = pd.read_csv(src_dir / "ohlcv.csv")
        ts_sorted = sorted(df["timestamp"].unique())
        keep_ts = set(ts_sorted[::stride])
        keep_ts.add(ts_sorted[-1])
        # Keep each delisted asset's final bar so delisting liquidation stays intact
        for _, grp in df.groupby("asset_id"):
            keep_ts.add(grp["timestamp"].max())
        df[df["timestamp"].isin(keep_ts)].to_csv(dst_dir / "ohlcv.csv", index=False)

    return dest


def test_benchmark_suite_and_cli_outputs(tmp_path: Path) -> None:
    res_dir = _build_strided_resources(tmp_path)
    md_out = tmp_path / "docs" / "research-report.md"
    json_out = tmp_path / "resources" / "reports" / "benchmark_report.json"

    exit_code = benchmark_cli_main(
        [
            "--seed",
            "42",
            "--n-permutations",
            "5",
            "--resources-dir",
            str(res_dir),
            "--output-md",
            str(md_out),
            "--output-json",
            str(json_out),
            "--quiet",
        ]
    )
    assert exit_code == 0
    assert md_out.exists()
    assert json_out.exists()

    payload = json.loads(json_out.read_text(encoding="utf-8"))
    json.dumps(payload, allow_nan=False)

    assert payload["total_strategies"] == 18
    assert payload["clean_count"] == 6
    assert payload["leaky_count"] == 6
    assert payload["flawed_count"] == 6
    assert payload["true_positive_rate"] == 1.0
    assert payload["false_positive_rate"] == 0.0
    assert payload["flawed_detection_rate"] == 1.0

    by_name = {row["strategy_name"]: row for row in payload["strategies"]}
    assert by_name["flaw_illiquid_altcoin"]["dataset_name"] == "crypto_24x7_sample"
    assert by_name["flaw_high_turnover_cost"]["dataset_name"] == "crypto_24x7_sample"
    assert by_name["clean_sma_cross"]["dataset_name"] == "equities_pit_sample"

    md_text = md_out.read_text(encoding="utf-8")
    assert "# QuantCheck Empirical Research Report" in md_text
    for name in by_name:
        assert name in md_text


def test_benchmark_suite_determinism(tmp_path: Path) -> None:
    res_dir = _build_strided_resources(tmp_path, eq_stride=10, cr_stride=6)
    res1 = run_benchmark_suite(
        seed=7,
        n_permutations=4,
        resources_dir=res_dir,
        run_wfo=False,
        run_causal_prefix=False,
    )
    res2 = run_benchmark_suite(
        seed=7,
        n_permutations=4,
        resources_dir=res_dir,
        run_wfo=False,
        run_causal_prefix=False,
    )

    assert len(res1["strategies"]) == 18
    for r1, r2 in zip(res1["strategies"], res2["strategies"], strict=True):
        assert r1["strategy_name"] == r2["strategy_name"]
        assert r1["realistic_cagr"] == r2["realistic_cagr"]
        assert r1["mcpt_p_value"] == r2["mcpt_p_value"]
