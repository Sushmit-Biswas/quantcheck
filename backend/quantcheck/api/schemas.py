"""Pydantic v2 request and response DTOs for QuantCheck REST API."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class HealthOut(BaseModel):
    """Liveness and database connectivity response."""

    status: Literal["ok", "error"]
    database: Literal["connected", "error"]
    version: str = "1.0.0"


class DatasetOut(BaseModel):
    """Dataset metadata response."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    asset_class: Literal["equities", "crypto"]
    annualization_factor: int
    n_assets: int
    n_bars: int
    delisted_count: int
    date_start: str
    date_end: str
    sha256: str
    created_at: datetime


class StrategyCreate(BaseModel):
    """Request body for registering a custom Python strategy."""

    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    code: str = Field(min_length=1)
    default_params: dict[str, Any] = Field(default_factory=dict)


class StrategyOut(BaseModel):
    """Registered or built-in strategy response."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: str
    code: str
    code_sha256: str
    strategy_type: str
    default_params: dict[str, Any]
    created_at: datetime


class AuditCreate(BaseModel):
    """Request body for launching an asynchronous adversarial audit."""

    strategy_id: str = Field(min_length=1)
    dataset_id: str = Field(min_length=1)
    seed: int = 42
    cost_preset: Literal[
        "auto",
        "equities_large_cap",
        "equities_small_cap",
        "crypto_cex_spot",
        "crypto_cex_perp",
    ] = "auto"
    cost_multiplier: float = Field(default=1.0, ge=0.0)
    initial_capital: float = Field(default=100_000.0, gt=0.0)
    n_permutations: int = Field(default=200, ge=1, le=5000)
    n_trials: int = Field(default=1, ge=1, le=10000)
    run_wfo: bool = True
    wfo_mode: Literal["rolling", "anchored"] = "rolling"
    run_causal_prefix: bool = True
    strategy_params: dict[str, Any] = Field(default_factory=dict)
    order_type: Literal["market", "limit"] = "market"
    risk_free_rate: float = 0.0


class FindingOut(BaseModel):
    """Normalized red-team finding response."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    category: str
    rule_id: str
    severity: Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]
    line: int | None = None
    col: int | None = None
    snippet: str | None = None
    message: str
    remediation: str


class AuditRunSummary(BaseModel):
    """Compact audit run summary for list and 202 creation responses."""

    id: str
    strategy_id: str
    strategy_name: str
    dataset_id: str
    dataset_name: str
    status: Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]
    verdict: Literal["PASS", "WARNING", "FAIL"] | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None


class AuditRunDetail(AuditRunSummary):
    """Full audit run detail including config, AuditReport JSON, Markdown, and findings."""

    config: dict[str, Any]
    report_json: dict[str, Any] | None = None
    report_markdown: str | None = None
    findings: list[FindingOut] = Field(default_factory=list)


class BenchmarkRequest(BaseModel):
    """Request body for launching an asynchronous 18-strategy benchmark run."""

    seed: int = 42
    n_permutations: int = Field(default=200, ge=1, le=5000)


class BenchmarkRunOut(BaseModel):
    """Benchmark run status and empirical summary response."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    status: Literal["PENDING", "RUNNING", "COMPLETED", "FAILED"]
    seed: int
    n_permutations: int
    total_strategies: int
    clean_count: int
    leaky_count: int
    flawed_count: int
    true_positive_rate: float | None = None
    false_positive_rate: float | None = None
    summary_json: dict[str, Any] | None = None
    markdown_report: str | None = None
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
