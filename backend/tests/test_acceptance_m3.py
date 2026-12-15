"""Independent black-box acceptance tests for QuantCheck M3 (API, DB, Worker & Docker).

Verified strictly against SPEC.md section 3 and frontend/src/types/audit.ts
using an isolated temporary SQLite database and temporary resources directory.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient

from main import create_app
from quantcheck.config import get_settings
from quantcheck.db.session import configure_database

REPO_ROOT = Path(__file__).resolve().parents[2]
REAL_RESOURCES_DIR = REPO_ROOT / "resources"


@pytest.fixture()
def api_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[TestClient, None, None]:
    """Provide a TestClient backed by an isolated SQLite DB and copied resources dir."""
    res_dir = tmp_path / "resources"
    shutil.copytree(REAL_RESOURCES_DIR / "datasets", res_dir / "datasets")
    shutil.copytree(REAL_RESOURCES_DIR / "strategies", res_dir / "strategies")

    db_file = tmp_path / "quantcheck_m3_acceptance.db"
    db_url = f"sqlite+pysqlite:///{db_file.as_posix()}"

    monkeypatch.setenv("QUANTCHECK_RESOURCES_DIR", str(res_dir))
    monkeypatch.setenv("DATABASE_URL", db_url)
    get_settings.cache_clear()
    configure_database(db_url)

    app = create_app()
    with TestClient(app) as client:
        yield client

    get_settings.cache_clear()


def _poll_audit_until_terminal(
    client: TestClient,
    audit_id: str,
    timeout_s: float = 60.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        resp = client.get(f"/api/audits/{audit_id}")
        assert resp.status_code == 200
        body = resp.json()
        if body["status"] in {"COMPLETED", "FAILED"}:
            return body
        time.sleep(0.1)
    raise AssertionError(f"Audit {audit_id} did not finish within {timeout_s}s")


def _build_valid_ohlcv_csv(n_bars: int = 40) -> bytes:
    dates = pd.date_range("2024-01-01", periods=n_bars, freq="D", tz="UTC")
    rng = np.random.default_rng(314)
    closes = 100.0 * np.cumprod(1.0 + rng.normal(0.0005, 0.01, size=n_bars))
    opens = np.concatenate([[100.0], closes[:-1]])
    df = pd.DataFrame(
        {
            "timestamp": dates.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "asset_id": "CUSTOM_EQ",
            "symbol": "CEQ",
            "open": opens,
            "high": np.maximum(opens, closes) * 1.005,
            "low": np.minimum(opens, closes) * 0.995,
            "close": closes,
            "volume": 50_000.0,
            "adv": 5_000_000.0,
            "spread_bps": 4.0,
        }
    )
    return df.to_csv(index=False).encode("utf-8")


# ---------------------------------------------------------------------------
# 1. Health & Seeded Built-ins
# ---------------------------------------------------------------------------


def test_health_endpoint_contract(api_client: TestClient) -> None:
    resp = api_client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ok",
        "database": "connected",
        "version": "1.0.0",
    }


def test_seeded_datasets_and_18_strategies(api_client: TestClient) -> None:
    ds_resp = api_client.get("/api/datasets")
    assert ds_resp.status_code == 200
    datasets = ds_resp.json()
    by_name = {d["name"]: d for d in datasets}
    assert {"equities_pit_sample", "crypto_24x7_sample"}.issubset(by_name.keys())

    eq = by_name["equities_pit_sample"]
    assert eq["asset_class"] == "equities"
    assert eq["annualization_factor"] == 252
    assert eq["n_assets"] == 10
    assert eq["delisted_count"] == 3
    assert {
        "id",
        "name",
        "asset_class",
        "annualization_factor",
        "n_assets",
        "n_bars",
        "delisted_count",
        "date_start",
        "date_end",
        "sha256",
        "created_at",
    }.issubset(eq.keys())

    cr = by_name["crypto_24x7_sample"]
    assert cr["asset_class"] == "crypto"
    assert cr["annualization_factor"] == 365
    assert cr["n_assets"] == 8
    assert cr["delisted_count"] == 2

    st_resp = api_client.get("/api/strategies")
    assert st_resp.status_code == 200
    strategies = st_resp.json()
    assert len(strategies) == 18
    counts: dict[str, int] = {}
    for s in strategies:
        assert {
            "id",
            "name",
            "description",
            "code",
            "code_sha256",
            "strategy_type",
            "default_params",
            "created_at",
        }.issubset(s.keys())
        counts[s["strategy_type"]] = counts.get(s["strategy_type"], 0) + 1
    assert counts["builtin_clean"] == 6
    assert counts["builtin_leaky"] == 6
    assert counts["builtin_flawed"] == 6


# ---------------------------------------------------------------------------
# 2. Strategy & Dataset Creation / Validation
# ---------------------------------------------------------------------------


def test_post_strategies_validation_and_duplicate_conflict(api_client: TestClient) -> None:
    bad_resp = api_client.post(
        "/api/strategies",
        json={
            "name": "broken_syntax_strat",
            "description": "invalid python",
            "code": "def generate_signals(df:\n    return df['close']",
        },
    )
    assert bad_resp.status_code == 400

    valid_payload = {
        "name": "custom_acceptance_sma",
        "description": "Clean causal test strategy",
        "code": (
            "import pandas as pd\n"
            "def generate_signals(df: pd.DataFrame, params=None) -> pd.Series:\n"
            "    fast = (params or {}).get('fast', 5)\n"
            "    return (df['close'] > df['close'].rolling(fast).mean()).astype(float)\n"
        ),
        "default_params": {"fast": 5},
    }
    created = api_client.post("/api/strategies", json=valid_payload)
    assert created.status_code == 201
    s_out = created.json()
    assert s_out["name"] == "custom_acceptance_sma"
    assert s_out["strategy_type"] == "custom"
    assert len(s_out["code_sha256"]) == 64

    dup = api_client.post("/api/strategies", json=valid_payload)
    assert dup.status_code == 409

    listed = api_client.get("/api/strategies").json()
    assert any(s["id"] == s_out["id"] for s in listed)


def test_post_datasets_csv_upload_validation_and_conflict(api_client: TestClient) -> None:
    # 1. Non-UTF8 bytes -> 400
    bad_utf8 = api_client.post(
        "/api/datasets",
        data={"name": "bad_utf8_ds", "asset_class": "equities"},
        files={"file": ("bad.csv", b"\xff\xfe\x00\x80", "text/csv")},
    )
    assert bad_utf8.status_code == 400

    # 2. Missing required columns -> 400
    bad_cols = api_client.post(
        "/api/datasets",
        data={"name": "bad_cols_ds", "asset_class": "equities"},
        files={"file": ("bad_cols.csv", b"timestamp,close\n2024-01-01T00:00:00Z,100.0\n", "text/csv")},
    )
    assert bad_cols.status_code == 400

    # 3. Valid CSV upload -> 201
    csv_bytes = _build_valid_ohlcv_csv(n_bars=40)
    ok_resp = api_client.post(
        "/api/datasets",
        data={"name": "custom_acceptance_ds", "asset_class": "equities"},
        files={"file": ("custom.csv", csv_bytes, "text/csv")},
    )
    assert ok_resp.status_code == 201
    ds_out = ok_resp.json()
    assert ds_out["name"] == "custom_acceptance_ds"
    assert ds_out["asset_class"] == "equities"
    assert ds_out["annualization_factor"] == 252
    assert ds_out["n_assets"] == 1
    assert ds_out["n_bars"] == 40
    assert len(ds_out["sha256"]) == 64

    # 4. Duplicate dataset name -> 409
    dup_resp = api_client.post(
        "/api/datasets",
        data={"name": "custom_acceptance_ds", "asset_class": "equities"},
        files={"file": ("custom.csv", csv_bytes, "text/csv")},
    )
    assert dup_resp.status_code == 409


# ---------------------------------------------------------------------------
# 3. Full E2E Audit Flow, Report Export & Error Mapping
# ---------------------------------------------------------------------------


def test_audit_not_found_and_pre_completion_report_conflict(
    api_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert api_client.get("/api/audits/does-not-exist").status_code == 404
    assert api_client.get("/api/audits/does-not-exist/report").status_code == 404

    strategies = {s["name"]: s for s in api_client.get("/api/strategies").json()}
    datasets = {d["name"]: d for d in api_client.get("/api/datasets").json()}

    # Prevent background task from running so the audit remains PENDING
    monkeypatch.setattr(BackgroundTasks, "add_task", lambda self, *args, **kwargs: None)
    create_resp = api_client.post(
        "/api/audits",
        json={
            "strategy_id": strategies["clean_sma_cross"]["id"],
            "dataset_id": datasets["equities_pit_sample"]["id"],
            "n_permutations": 10,
        },
    )
    assert create_resp.status_code == 202
    pending = create_resp.json()
    assert pending["status"] == "PENDING"

    report_conflict = api_client.get(f"/api/audits/{pending['id']}/report")
    assert report_conflict.status_code == 409


def test_full_e2e_audit_flow_clean_and_leaky_strategies(api_client: TestClient) -> None:
    strategies = {s["name"]: s for s in api_client.get("/api/strategies").json()}
    datasets = {d["name"]: d for d in api_client.get("/api/datasets").json()}

    clean_id = strategies["clean_sma_cross"]["id"]
    eq_id = datasets["equities_pit_sample"]["id"]

    launch = api_client.post(
        "/api/audits",
        json={
            "strategy_id": clean_id,
            "dataset_id": eq_id,
            "seed": 42,
            "cost_preset": "auto",
            "cost_multiplier": 1.0,
            "initial_capital": 100_000.0,
            "n_permutations": 15,
            "n_trials": 4,
            "run_wfo": True,
            "wfo_mode": "rolling",
            "run_causal_prefix": True,
            "strategy_params": {"fast": 10, "slow": 40},
            "order_type": "market",
            "risk_free_rate": 0.0,
        },
    )
    assert launch.status_code == 202
    summary = launch.json()
    assert summary["status"] == "PENDING"
    assert {
        "id",
        "strategy_id",
        "strategy_name",
        "dataset_id",
        "dataset_name",
        "status",
        "verdict",
        "error_message",
        "created_at",
        "started_at",
        "completed_at",
    }.issubset(summary.keys())

    detail = _poll_audit_until_terminal(api_client, summary["id"])
    assert detail["status"] == "COMPLETED"
    assert detail["verdict"] in {"PASS", "WARNING", "FAIL"}
    assert detail["error_message"] is None
    assert {"config", "report_json", "report_markdown", "findings"}.issubset(detail.keys())

    report = detail["report_json"]
    assert report is not None
    # Strictly JSON-safe (no NaN/Inf)
    json.dumps(report, allow_nan=False)

    # Match frontend/src/types/audit.ts AuditReport v1.0.0 contract
    assert report["schema_version"] == "1.0.0"
    assert {
        "schema_version",
        "metadata",
        "naive_metrics",
        "realistic_metrics",
        "delta_summary",
        "cost_attribution",
        "cost_stress_sweep",
        "aum_capacity_curve",
        "capacity_ceiling_aum",
        "survivorship_summary",
        "wfo_summary",
        "mcpt_summary",
        "dsr_summary",
        "equity_curve",
        "findings",
        "verdict",
    }.issubset(report.keys())
    assert {
        "audit_id",
        "strategy_id",
        "strategy_name",
        "strategy_hash",
        "dataset_id",
        "dataset_name",
        "dataset_checksum",
        "asset_class",
        "annualization_factor",
        "seed",
        "cost_preset",
        "cost_multiplier",
        "initial_capital",
        "generated_at",
    }.issubset(report["metadata"].keys())
    assert report["mcpt_summary"]["n_permutations"] == 15
    assert report["wfo_summary"] is not None
    assert len(report["equity_curve"]) > 0
    assert {
        "timestamp",
        "naive_equity",
        "realistic_equity",
        "naive_drawdown",
        "realistic_drawdown",
    }.issubset(report["equity_curve"][0].keys())

    # Export JSON & Markdown attachments
    rep_json = api_client.get(f"/api/audits/{summary['id']}/report?format=json")
    assert rep_json.status_code == 200
    assert "attachment" in rep_json.headers.get("content-disposition", "").lower()
    assert rep_json.json()["metadata"]["audit_id"] == summary["id"]

    rep_md = api_client.get(f"/api/audits/{summary['id']}/report?format=markdown")
    assert rep_md.status_code == 200
    assert "attachment" in rep_md.headers.get("content-disposition", "").lower()
    assert len(rep_md.text) > 200

    # Custom leaky strategy must yield verdict == "FAIL" + AST findings
    leaky_create = api_client.post(
        "/api/strategies",
        json={
            "name": "custom_leaky_shift_e2e",
            "description": "Negative shift lookahead",
            "code": (
                "import pandas as pd\n"
                "def generate_signals(df: pd.DataFrame, params=None) -> pd.Series:\n"
                "    return (df['close'].shift(-1) > df['close']).astype(float)\n"
            ),
        },
    )
    assert leaky_create.status_code == 201
    leaky_id = leaky_create.json()["id"]

    leaky_launch = api_client.post(
        "/api/audits",
        json={
            "strategy_id": leaky_id,
            "dataset_id": eq_id,
            "n_permutations": 10,
            "run_wfo": False,
        },
    )
    assert leaky_launch.status_code == 202
    leaky_detail = _poll_audit_until_terminal(api_client, leaky_launch.json()["id"])
    assert leaky_detail["status"] == "COMPLETED"
    assert leaky_detail["verdict"] == "FAIL"
    assert any(
        f["category"] == "AST" and f["rule_id"] == "LOOKAHEAD_NEGATIVE_SHIFT"
        for f in leaky_detail["findings"]
    )
    for f in leaky_detail["findings"]:
        assert {
            "id",
            "category",
            "rule_id",
            "severity",
            "line",
            "col",
            "snippet",
            "message",
            "remediation",
        }.issubset(f.keys())

    # Audit listing returns newest first
    runs = api_client.get("/api/audits?limit=10").json()
    assert len(runs) >= 2
    assert runs[0]["id"] == leaky_launch.json()["id"]


# ---------------------------------------------------------------------------
# 4. Static Docker Compose Configuration Validation
# ---------------------------------------------------------------------------


def test_docker_compose_config_validates_statically() -> None:
    proc = subprocess.run(
        ["docker", "compose", "config", "--quiet"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert proc.returncode == 0, f"docker compose config failed: {proc.stderr}"
