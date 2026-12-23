"""Alembic schema migration tests for SQLite execution and PostgreSQL DDL generation."""

from __future__ import annotations

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command
from quantcheck.db.models import Base

BACKEND_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TABLES = {"strategies", "datasets", "audit_runs", "findings", "benchmark_runs"}


def _make_alembic_config(database_url: str) -> Config:
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    cfg.attributes["database_url"] = database_url
    cfg.attributes["skip_logging_config"] = True
    return cfg


def test_alembic_upgrade_downgrade_roundtrip_and_metadata_sync(tmp_path: Path) -> None:
    db_file = tmp_path / "migrations_test.db"
    db_url = f"sqlite:///{db_file}"
    cfg = _make_alembic_config(db_url)

    # Upgrade from empty database to head
    command.upgrade(cfg, "head")

    engine = create_engine(db_url, future=True)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert EXPECTED_TABLES.issubset(tables)

        # Verify columns and indexes match SQLAlchemy ORM metadata
        for table_name in EXPECTED_TABLES:
            db_cols = {c["name"] for c in inspector.get_columns(table_name)}
            orm_cols = {c.name for c in Base.metadata.tables[table_name].columns}
            assert db_cols == orm_cols

        audit_indexes = {idx["name"] for idx in inspector.get_indexes("audit_runs")}
        assert {"ix_audit_runs_dataset_id", "ix_audit_runs_strategy_id"}.issubset(audit_indexes)
        finding_indexes = {idx["name"] for idx in inspector.get_indexes("findings")}
        assert "ix_findings_audit_run_id" in finding_indexes

        # Confirm zero autogenerate drift between migrations and ORM models
        command.check(cfg)
    finally:
        engine.dispose()

    # Downgrade cleanly back to base
    command.downgrade(cfg, "base")
    engine = create_engine(db_url, future=True)
    try:
        remaining = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.isdisjoint(remaining)
    finally:
        engine.dispose()

    # Re-upgrade idempotently
    command.upgrade(cfg, "head")
    engine = create_engine(db_url, future=True)
    try:
        assert EXPECTED_TABLES.issubset(set(inspect(engine).get_table_names()))
    finally:
        engine.dispose()


def test_alembic_offline_postgresql_ddl_uses_jsonb(capsys: pytest.CaptureFixture[str]) -> None:
    cfg = _make_alembic_config("postgresql+psycopg://localhost:5432/quantcheck")
    command.upgrade(cfg, "head", sql=True)
    sql = capsys.readouterr().out

    assert "CREATE TABLE strategies" in sql
    assert "CREATE TABLE datasets" in sql
    assert "CREATE TABLE audit_runs" in sql
    assert "CREATE TABLE findings" in sql
    assert "CREATE TABLE benchmark_runs" in sql
    assert "JSONB" in sql
    assert "ON DELETE CASCADE" in sql
