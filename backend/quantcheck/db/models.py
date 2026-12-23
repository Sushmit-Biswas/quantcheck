"""SQLAlchemy 2.0 ORM models for QuantCheck (PostgreSQL 16 JSONB + SQLite compatible)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _new_uuid() -> str:
    return str(uuid.uuid4())


JSONType = JSON().with_variant(JSONB, "postgresql")


class Base(DeclarativeBase):
    """Declarative base for all QuantCheck ORM tables."""


class Strategy(Base):
    """Registered or built-in Python trading strategy."""

    __tablename__ = "strategies"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    code: Mapped[str] = mapped_column(Text, nullable=False)
    code_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    strategy_type: Mapped[str] = mapped_column(String(32), nullable=False, default="custom")
    default_params: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    audit_runs: Mapped[list[AuditRun]] = relationship(
        back_populates="strategy",
        cascade="all, delete-orphan",
    )


class Dataset(Base):
    """Historical OHLCV + Point-in-Time universe dataset metadata."""

    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    asset_class: Mapped[str] = mapped_column(String(16), nullable=False)
    annualization_factor: Mapped[int] = mapped_column(Integer, nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    universe_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    n_assets: Mapped[int] = mapped_column(Integer, nullable=False)
    n_bars: Mapped[int] = mapped_column(Integer, nullable=False)
    delisted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    date_start: Mapped[str] = mapped_column(String(32), nullable=False)
    date_end: Mapped[str] = mapped_column(String(32), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )

    audit_runs: Mapped[list[AuditRun]] = relationship(
        back_populates="dataset",
        cascade="all, delete-orphan",
    )


class AuditRun(Base):
    """Asynchronous adversarial audit execution record."""

    __tablename__ = "audit_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    strategy_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("strategies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dataset_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    verdict: Mapped[str | None] = mapped_column(String(16), nullable=True)
    config: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    report_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    report_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    strategy: Mapped[Strategy] = relationship(back_populates="audit_runs")
    dataset: Mapped[Dataset] = relationship(back_populates="audit_runs")
    findings: Mapped[list[Finding]] = relationship(
        back_populates="audit_run",
        cascade="all, delete-orphan",
    )


class Finding(Base):
    """Individual red-team finding linked to an AuditRun."""

    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    audit_run_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("audit_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    rule_id: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    col: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    remediation: Mapped[str] = mapped_column(Text, nullable=False)

    audit_run: Mapped[AuditRun] = relationship(back_populates="findings")


class BenchmarkRun(Base):
    """18-strategy empirical benchmark suite execution record."""

    __tablename__ = "benchmark_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_uuid)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    seed: Mapped[int] = mapped_column(Integer, nullable=False, default=42)
    n_permutations: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    total_strategies: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    clean_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    leaky_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    flawed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    true_positive_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    false_positive_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    summary_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    markdown_report: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
