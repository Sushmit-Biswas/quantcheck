"""Integration test for PaperTrade Arena graduation-bundle export endpoint."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from main import create_app  # noqa: E402
from quantcheck.db.models import AuditRun, Base, Dataset, Strategy  # noqa: E402
from quantcheck.db.session import get_db  # noqa: E402


def test_graduation_bundle_error_and_success_contracts() -> None:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    session_local = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)

    app = create_app()

    def _override_db():
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)

    # 1. Missing audit -> 404
    assert client.get("/api/audits/missing-id/graduation-bundle").status_code == 404

    with session_local() as db:
        strat = Strategy(
            id="s1",
            name="pass_ref",
            description="Reference PASS",
            code="def generate_signals(df, params=None):\n    return (df['close'] > 0).astype(float)\n",
            code_sha256="0" * 64,
            strategy_type="custom",
            default_params={"fast": 10, "slow": 40},
        )
        ds = Dataset(
            id="d1",
            name="ds_ref",
            asset_class="equities",
            annualization_factor=252,
            file_path="datasets/equities_pit_sample/ohlcv.csv",
            universe_path="datasets/equities_pit_sample/universe.csv",
            n_assets=10,
            n_bars=100,
            delisted_count=1,
            date_start="2020-01-01",
            date_end="2020-05-01",
            sha256="1" * 64,
        )
        pending = AuditRun(id="a_pending", strategy_id="s1", dataset_id="d1", status="PENDING")
        done = AuditRun(
            id="a_done",
            strategy_id="s1",
            dataset_id="d1",
            status="COMPLETED",
            verdict="PASS",
            report_json={
                "schema_version": "1.0.0",
                "metadata": {"strategy_name": "pass_ref", "dataset_id": "ds_ref"},
                "verdict": "PASS",
                "realistic_metrics": {"ruin": False},
                "findings": [],
            },
        )
        db.add_all([strat, ds, pending, done])
        db.commit()

    # 2. Incomplete audit -> 409
    assert client.get("/api/audits/a_pending/graduation-bundle").status_code == 409

    # 3. Completed audit -> 200 finite JSON handoff bundle
    resp = client.get("/api/audits/a_done/graduation-bundle")
    assert resp.status_code == 200
    assert "attachment;" in resp.headers.get("Content-Disposition", "")
    payload = json.loads(resp.text)
    json.dumps(payload, allow_nan=False)
    assert payload["schema_version"] == "1.0.0"
    assert payload["strategy_name"] == "pass_ref"
    assert "def generate_signals" in payload["strategy_code"]
    assert payload["default_params"] == {"fast": 10, "slow": 40}
    assert payload["verdict"] == "PASS"
    assert payload["audit_report"]["verdict"] == "PASS"
    engine.dispose()
