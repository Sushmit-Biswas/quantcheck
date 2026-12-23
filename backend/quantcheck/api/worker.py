"""Asynchronous BackgroundTasks workers for audit runs and 18-strategy benchmarks."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from quantcheck.benchmark.report_builder import build_benchmark_json, build_benchmark_markdown
from quantcheck.benchmark.runner import run_benchmark_suite
from quantcheck.config import get_settings
from quantcheck.data.loader import load_dataset
from quantcheck.db import session as db_session
from quantcheck.db.models import AuditRun, BenchmarkRun, Dataset, Finding, Strategy
from quantcheck.db.seed import load_strategy_manifest_entries
from quantcheck.redteam.report import run_full_audit, sanitize_json


def _resolve_resource_path(resources_dir: Path, rel_path: str) -> Path:
    root = resources_dir.resolve()
    candidate = (root / rel_path).resolve()
    if not candidate.is_relative_to(root):
        raise ValueError(f"Invalid resource path outside QUANTCHECK_RESOURCES_DIR: {rel_path}")
    return candidate


def _lookup_manifest_param_grid(
    strategy_name: str,
    resources_dir: Path,
) -> dict[str, list[Any]] | list[dict[str, Any]] | None:
    for entry in load_strategy_manifest_entries(resources_dir):
        if entry["name"] == strategy_name:
            return entry.get("param_grid")
    return None


def execute_audit_job(
    audit_run_id: str,
    session_factory: sessionmaker[Session] | None = None,
    resources_dir: Path | None = None,
) -> None:
    """Run full adversarial audit pipeline in background and persist AuditReport + Findings."""
    factory = session_factory or db_session.get_session_factory()
    settings = get_settings()
    res_root = (Path(resources_dir) if resources_dir is not None else settings.resources_path).resolve()

    db = factory()
    try:
        audit = db.scalar(select(AuditRun).where(AuditRun.id == audit_run_id))
        if audit is None:
            return

        strategy = db.scalar(select(Strategy).where(Strategy.id == audit.strategy_id))
        dataset = db.scalar(select(Dataset).where(Dataset.id == audit.dataset_id))
        if strategy is None or dataset is None:
            audit.status = "FAILED"
            audit.error_message = "Associated strategy or dataset not found."
            audit.completed_at = datetime.now(UTC)
            db.commit()
            return

        audit.status = "RUNNING"
        audit.started_at = datetime.now(UTC)
        audit.error_message = None
        db.commit()

        ohlcv_path = _resolve_resource_path(res_root, dataset.file_path)
        uni_path = (
            _resolve_resource_path(res_root, dataset.universe_path)
            if dataset.universe_path
            else None
        )
        bundle = load_dataset(
            ohlcv_source=ohlcv_path,
            universe_source=uni_path,
            asset_class=dataset.asset_class,
            name=dataset.name,
        )

        cfg = dict(audit.config or {})
        merged_params = dict(strategy.default_params or {})
        if isinstance(cfg.get("strategy_params"), dict):
            merged_params.update(cfg["strategy_params"])

        param_grid = None
        if strategy.strategy_type != "custom":
            param_grid = _lookup_manifest_param_grid(strategy.name, res_root)

        use_sandbox = strategy.strategy_type == "custom"

        report_json, report_md, norm_findings = run_full_audit(
            strategy_code=strategy.code,
            dataset=bundle,
            audit_id=audit.id,
            strategy_id=strategy.id,
            strategy_name=strategy.name,
            dataset_id=dataset.id,
            seed=int(cfg.get("seed", 42)),
            cost_preset=str(cfg.get("cost_preset", "auto")),
            cost_multiplier=float(cfg.get("cost_multiplier", 1.0)),
            initial_capital=float(cfg.get("initial_capital", 100_000.0)),
            n_permutations=int(cfg.get("n_permutations", 200)),
            n_trials=int(cfg.get("n_trials", 1)),
            run_wfo=bool(cfg.get("run_wfo", True)),
            wfo_mode=cfg.get("wfo_mode", "rolling"),
            run_causal_prefix=bool(cfg.get("run_causal_prefix", True)),
            strategy_params=merged_params,
            param_grid=param_grid,
            order_type=cfg.get("order_type", "market"),
            risk_free_rate=float(cfg.get("risk_free_rate", 0.0)),
            use_sandbox=use_sandbox,
            timeout_s=float(settings.SANDBOX_TIMEOUT_S),
        )

        clean_report = sanitize_json(report_json)

        db.execute(delete(Finding).where(Finding.audit_run_id == audit.id))
        for item in norm_findings:
            db.add(
                Finding(
                    id=str(item["id"]),
                    audit_run_id=audit.id,
                    category=str(item["category"]),
                    rule_id=str(item["rule_id"]),
                    severity=str(item["severity"]),
                    line=item.get("line"),
                    col=item.get("col"),
                    snippet=item.get("snippet"),
                    message=str(item["message"]),
                    remediation=str(item["remediation"]),
                )
            )

        audit.status = "COMPLETED"
        audit.verdict = str(clean_report["verdict"])
        audit.report_json = clean_report
        audit.report_markdown = report_md
        audit.completed_at = datetime.now(UTC)
        db.commit()
    except Exception as exc:
        db.rollback()
        audit = db.scalar(select(AuditRun).where(AuditRun.id == audit_run_id))
        if audit is not None:
            audit.status = "FAILED"
            audit.error_message = str(exc)
            audit.completed_at = datetime.now(UTC)
            db.commit()
    finally:
        db.close()


def execute_benchmark_job(
    benchmark_id: str,
    session_factory: sessionmaker[Session] | None = None,
    resources_dir: Path | None = None,
) -> None:
    """Run the 18-strategy empirical benchmark suite asynchronously and persist results."""
    factory = session_factory or db_session.get_session_factory()
    settings = get_settings()
    res_root = (Path(resources_dir) if resources_dir is not None else settings.resources_path).resolve()

    db = factory()
    try:
        bench = db.scalar(select(BenchmarkRun).where(BenchmarkRun.id == benchmark_id))
        if bench is None:
            return

        bench.status = "RUNNING"
        bench.started_at = datetime.now(UTC)
        bench.error_message = None
        db.commit()

        raw_result = run_benchmark_suite(
            seed=int(bench.seed),
            n_permutations=int(bench.n_permutations),
            resources_dir=res_root,
            use_sandbox=False,
            run_wfo=True,
            run_causal_prefix=True,
            verbose=False,
        )
        summary_json = build_benchmark_json(raw_result)
        markdown_report = build_benchmark_markdown(summary_json)

        bench.total_strategies = int(summary_json["total_strategies"])
        bench.clean_count = int(summary_json["clean_count"])
        bench.leaky_count = int(summary_json["leaky_count"])
        bench.flawed_count = int(summary_json["flawed_count"])
        bench.true_positive_rate = summary_json["true_positive_rate"]
        bench.false_positive_rate = summary_json["false_positive_rate"]
        bench.summary_json = summary_json
        bench.markdown_report = markdown_report
        bench.status = "COMPLETED"
        bench.completed_at = datetime.now(UTC)
        db.commit()
    except Exception as exc:
        db.rollback()
        bench = db.scalar(select(BenchmarkRun).where(BenchmarkRun.id == benchmark_id))
        if bench is not None:
            bench.status = "FAILED"
            bench.error_message = str(exc)
            bench.completed_at = datetime.now(UTC)
            db.commit()
    finally:
        db.close()
