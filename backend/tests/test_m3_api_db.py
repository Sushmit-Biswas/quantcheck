"""M3 integration tests for DB models, seeding, FastAPI REST endpoints, and async workers."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from main import app
from quantcheck.config import get_settings
from quantcheck.db.models import AuditRun
from quantcheck.db.seed import seed_builtin_data
from quantcheck.db.session import configure_database, get_db, init_db


def _copy_resources_strided(src_resources: Path, test_resources: Path, stride: int = 8) -> None:
    shutil.copytree(src_resources / "strategies", test_resources / "strategies")
    (test_resources / "reports").mkdir(parents=True, exist_ok=True)
    for name in ("equities_pit_sample", "crypto_24x7_sample"):
        src_dir = src_resources / "datasets" / name
        dst_dir = test_resources / "datasets" / name
        dst_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_dir / "universe.csv", dst_dir / "universe.csv")
        df = pd.read_csv(src_dir / "ohlcv.csv")
        ts_sorted = sorted(df["timestamp"].unique())
        keep_ts = set(ts_sorted[::stride])
        keep_ts.add(ts_sorted[-1])
        for _, grp in df.groupby("asset_id"):
            keep_ts.add(grp["timestamp"].max())
        df[df["timestamp"].isin(keep_ts)].to_csv(dst_dir / "ohlcv.csv", index=False)


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Configure an isolated SQLite DB + isolated resources copy for API tests."""
    repo_root = Path(__file__).resolve().parents[2]
    src_resources = repo_root / "resources"
    test_resources = tmp_path / "resources"

    _copy_resources_strided(src_resources, test_resources, stride=8)

    db_path = tmp_path / "test_quantcheck.db"
    db_url = f"sqlite+pysqlite:///{db_path.as_posix()}"

    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("QUANTCHECK_RESOURCES_DIR", str(test_resources))
    get_settings.cache_clear()

    _, session_factory = configure_database(db_url)
    init_db()

    def _override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        yield client, session_factory, test_resources

    app.dependency_overrides.clear()
    get_settings.cache_clear()


def test_seed_idempotency_and_catalog_endpoints(api_client) -> None:
    client, session_factory, test_resources = api_client

    # Health endpoint
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok", "database": "connected", "version": "1.0.0"}

    # Datasets seeded (2)
    ds_resp = client.get("/api/datasets")
    assert ds_resp.status_code == 200
    datasets = ds_resp.json()
    assert len(datasets) == 2
    by_name = {d["name"]: d for d in datasets}
    assert by_name["equities_pit_sample"]["annualization_factor"] == 252
    assert by_name["equities_pit_sample"]["delisted_count"] == 3
    assert by_name["crypto_24x7_sample"]["annualization_factor"] == 365
    assert by_name["crypto_24x7_sample"]["delisted_count"] == 2

    # Strategies seeded (18)
    st_resp = client.get("/api/strategies")
    assert st_resp.status_code == 200
    strategies = st_resp.json()
    assert len(strategies) == 18
    types = [s["strategy_type"] for s in strategies]
    assert types.count("builtin_clean") == 6
    assert types.count("builtin_leaky") == 6
    assert types.count("builtin_flawed") == 6

    # Re-running seed_builtin_data must be strictly idempotent
    with session_factory() as db:
        second = seed_builtin_data(db, resources_dir=test_resources)
        assert second == {"datasets_inserted": 0, "strategies_inserted": 0}


def test_strategy_and_dataset_upload_validation_and_errors(api_client) -> None:
    client, _, test_resources = api_client

    # 1. Valid custom strategy -> 201
    good_code = (
        "import pandas as pd\n"
        "def generate_signals(df: pd.DataFrame, params=None):\n"
        "    fast = int((params or {}).get('fast', 5))\n"
        "    return (df['close'] > df['close'].rolling(fast).mean()).astype(float).fillna(0.0)\n"
    )
    resp_ok = client.post(
        "/api/strategies",
        json={
            "name": "custom_test_sma",
            "description": "Custom SMA test",
            "code": good_code,
            "default_params": {"fast": 5},
        },
    )
    assert resp_ok.status_code == 201
    created_strat = resp_ok.json()
    assert created_strat["strategy_type"] == "custom"
    assert created_strat["name"] == "custom_test_sma"
    assert len(created_strat["code_sha256"]) == 64

    # 2. Duplicate strategy name -> 409
    resp_dup = client.post(
        "/api/strategies",
        json={"name": "custom_test_sma", "code": good_code},
    )
    assert resp_dup.status_code == 409

    # 3. Syntax error in strategy code -> 400
    resp_syn = client.post(
        "/api/strategies",
        json={"name": "bad_syntax_strat", "code": "def broken(:\n    pass\n"},
    )
    assert resp_syn.status_code == 400

    # 4. Valid CSV dataset upload -> 201
    csv_bytes = (
        "timestamp,asset_id,symbol,open,high,low,close,volume\n"
        "2024-01-01T00:00:00Z,TEST_1,TST1,100,102,99,101,1000\n"
        "2024-01-02T00:00:00Z,TEST_1,TST1,101,103,100,102,1100\n"
        "2024-01-03T00:00:00Z,TEST_1,TST1,102,104,101,103,1200\n"
    ).encode("utf-8")
    ds_ok = client.post(
        "/api/datasets",
        data={"name": "custom_mini_eq", "asset_class": "equities"},
        files={"file": ("mini.csv", csv_bytes, "text/csv")},
    )
    assert ds_ok.status_code == 201
    ds_payload = ds_ok.json()
    assert ds_payload["name"] == "custom_mini_eq"
    assert ds_payload["n_assets"] == 1
    assert ds_payload["n_bars"] == 3
    assert any((test_resources / "datasets" / "uploads").glob("*/ohlcv.csv"))

    # 5. Duplicate dataset name -> 409
    ds_dup = client.post(
        "/api/datasets",
        data={"name": "custom_mini_eq", "asset_class": "equities"},
        files={"file": ("mini.csv", csv_bytes, "text/csv")},
    )
    assert ds_dup.status_code == 409

    # 6. Invalid CSV columns -> 400
    bad_csv = b"timestamp,close\n2024-01-01T00:00:00Z,100\n"
    ds_bad = client.post(
        "/api/datasets",
        data={"name": "bad_cols_ds", "asset_class": "equities"},
        files={"file": ("bad.csv", bad_csv, "text/csv")},
    )
    assert ds_bad.status_code == 400

    # 7. Non-UTF8 upload -> 400
    ds_utf8 = client.post(
        "/api/datasets",
        data={"name": "bad_utf8_ds", "asset_class": "crypto"},
        files={"file": ("bad.csv", b"\xff\xfe\x00\x80", "text/csv")},
    )
    assert ds_utf8.status_code == 400


def test_audit_lifecycle_sandbox_report_export_and_error_codes(api_client) -> None:
    client, session_factory, _ = api_client

    strategies = {s["name"]: s for s in client.get("/api/strategies").json()}
    datasets = {d["name"]: d for d in client.get("/api/datasets").json()}
    eq_id = datasets["equities_pit_sample"]["id"]

    # Unknown IDs -> 404
    assert (
        client.post(
            "/api/audits",
            json={"strategy_id": "missing-id", "dataset_id": eq_id},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/audits",
            json={"strategy_id": strategies["clean_sma_cross"]["id"], "dataset_id": "missing-ds"},
        ).status_code
        == 404
    )
    assert client.get("/api/audits/nonexistent-audit").status_code == 404
    assert client.get("/api/audits/nonexistent-audit/report").status_code == 404

    # Validation error -> 422
    assert (
        client.post(
            "/api/audits",
            json={
                "strategy_id": strategies["clean_sma_cross"]["id"],
                "dataset_id": eq_id,
                "cost_preset": "invalid_preset",
            },
        ).status_code
        == 422
    )

    # Report requested before COMPLETED -> 409
    with session_factory() as db:
        pending_audit = AuditRun(
            strategy_id=strategies["clean_sma_cross"]["id"],
            dataset_id=eq_id,
            status="PENDING",
            config={},
        )
        db.add(pending_audit)
        db.commit()
        pending_id = pending_audit.id

    assert client.get(f"/api/audits/{pending_id}/report?format=json").status_code == 409

    # Create a custom strategy (must execute via -I sandbox) and launch audit -> 202
    custom_code = (
        "import pandas as pd\n"
        "def generate_signals(df: pd.DataFrame, params=None):\n"
        "    sma_f = df['close'].rolling(10).mean()\n"
        "    sma_s = df['close'].rolling(30).mean()\n"
        "    return (sma_f > sma_s).astype(float).fillna(0.0)\n"
    )
    custom_strat = client.post(
        "/api/strategies",
        json={"name": "sandbox_sma_test", "code": custom_code},
    ).json()

    launch_resp = client.post(
        "/api/audits",
        json={
            "strategy_id": custom_strat["id"],
            "dataset_id": eq_id,
            "seed": 42,
            "n_permutations": 10,
            "run_wfo": False,
            "run_causal_prefix": True,
        },
    )
    assert launch_resp.status_code == 202
    launched = launch_resp.json()
    assert launched["status"] == "PENDING"
    audit_id = launched["id"]

    # TestClient executes BackgroundTasks before returning, so poll returns COMPLETED
    detail_resp = client.get(f"/api/audits/{audit_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["status"] == "COMPLETED"
    assert detail["verdict"] in {"PASS", "WARNING", "FAIL"}
    assert detail["report_json"] is not None
    assert detail["report_json"]["schema_version"] == "1.0.0"
    assert len(detail["report_json"]["equity_curve"]) > 0
    json.dumps(detail["report_json"], allow_nan=False)

    # List audits newest-first
    audits_list = client.get("/api/audits?limit=10").json()
    assert audits_list[0]["id"] == audit_id

    # Export JSON & Markdown reports
    exp_json = client.get(f"/api/audits/{audit_id}/report?format=json")
    assert exp_json.status_code == 200
    assert "attachment;" in exp_json.headers.get("content-disposition", "")
    parsed_export = exp_json.json()
    assert parsed_export["metadata"]["audit_id"] == audit_id

    exp_md = client.get(f"/api/audits/{audit_id}/report?format=markdown")
    assert exp_md.status_code == 200
    assert "attachment;" in exp_md.headers.get("content-disposition", "")
    assert "# QuantCheck Adversarial Audit Report" in exp_md.text

    # Built-in leaky strategy audit -> FAIL with persisted AST finding
    leaky_launch = client.post(
        "/api/audits",
        json={
            "strategy_id": strategies["leaky_neg_shift"]["id"],
            "dataset_id": eq_id,
            "seed": 42,
            "n_permutations": 10,
            "run_wfo": False,
            "run_causal_prefix": True,
        },
    )
    assert leaky_launch.status_code == 202
    leaky_detail = client.get(f"/api/audits/{leaky_launch.json()['id']}").json()
    assert leaky_detail["status"] == "COMPLETED"
    assert leaky_detail["verdict"] == "FAIL"
    assert any(f["rule_id"] == "LOOKAHEAD_NEGATIVE_SHIFT" for f in leaky_detail["findings"])


def test_benchmark_api_endpoints(api_client) -> None:
    client, _, _ = api_client

    # No benchmark yet -> 404
    assert client.get("/api/benchmarks/latest").status_code == 404
    assert client.get("/api/benchmarks/missing-id").status_code == 404

    # Launch benchmark -> 202
    launch = client.post(
        "/api/benchmarks/run",
        json={"seed": 42, "n_permutations": 4},
    )
    assert launch.status_code == 202
    bench_id = launch.json()["id"]

    # Poll specific + latest
    bench = client.get(f"/api/benchmarks/{bench_id}").json()
    assert bench["status"] == "COMPLETED"
    assert bench["total_strategies"] == 18
    assert bench["clean_count"] == 6
    assert bench["leaky_count"] == 6
    assert bench["flawed_count"] == 6
    assert bench["true_positive_rate"] == 1.0
    assert bench["false_positive_rate"] == 0.0
    assert len(bench["summary_json"]["strategies"]) == 18
    assert "# QuantCheck Empirical Research Report" in bench["markdown_report"]

    latest = client.get("/api/benchmarks/latest").json()
    assert latest["id"] == bench_id
