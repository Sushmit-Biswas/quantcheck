"""FastAPI REST API routes for QuantCheck."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import uuid
from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Body,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy import desc, select, text
from sqlalchemy.orm import Session, selectinload, sessionmaker

from quantcheck.api.schemas import (
    AuditCreate,
    AuditRunDetail,
    AuditRunSummary,
    BenchmarkRequest,
    BenchmarkRunOut,
    DatasetOut,
    FindingOut,
    HealthOut,
    StrategyCreate,
    StrategyOut,
)
from quantcheck.api.worker import execute_audit_job, execute_benchmark_job
from quantcheck.config import get_settings
from quantcheck.data.loader import DataValidationError, load_dataset
from quantcheck.db.models import AuditRun, BenchmarkRun, Dataset, Strategy
from quantcheck.db.session import get_db
from quantcheck.redteam.report import sanitize_json

router = APIRouter(prefix="/api", tags=["quantcheck"])

_SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}


def _session_factory_from_db(db: Session) -> sessionmaker[Session]:
    return sessionmaker(
        bind=db.get_bind(),
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


def _to_audit_summary(audit: AuditRun) -> AuditRunSummary:
    return AuditRunSummary(
        id=audit.id,
        strategy_id=audit.strategy_id,
        strategy_name=audit.strategy.name if audit.strategy is not None else "",
        dataset_id=audit.dataset_id,
        dataset_name=audit.dataset.name if audit.dataset is not None else "",
        status=audit.status,  # type: ignore[arg-type]
        verdict=audit.verdict,  # type: ignore[arg-type]
        error_message=audit.error_message,
        created_at=audit.created_at,
        started_at=audit.started_at,
        completed_at=audit.completed_at,
    )


@router.get("/health", response_model=HealthOut)
def health_check(db: Session = Depends(get_db)) -> HealthOut:
    """Liveness + database connectivity check."""
    settings = get_settings()
    try:
        db.execute(text("SELECT 1"))
        return HealthOut(status="ok", database="connected", version=settings.APP_VERSION)
    except Exception:
        return HealthOut(status="error", database="error", version=settings.APP_VERSION)


@router.get("/datasets", response_model=list[DatasetOut])
def list_datasets(db: Session = Depends(get_db)) -> list[DatasetOut]:
    """List all registered historical datasets."""
    rows = db.scalars(select(Dataset).order_by(Dataset.created_at.desc(), Dataset.name.asc())).all()
    return [DatasetOut.model_validate(row) for row in rows]


@router.post("/datasets", response_model=DatasetOut, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    name: str = Form(...),
    asset_class: Literal["equities", "crypto"] = Form(...),
    file: UploadFile = File(...),
    universe_file: UploadFile | None = File(default=None),
    db: Session = Depends(get_db),
) -> DatasetOut:
    """Upload and validate a custom OHLCV CSV (plus optional PIT universe CSV)."""
    clean_name = name.strip()
    if not clean_name or len(clean_name) > 120:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Dataset name must be between 1 and 120 characters.",
        )

    existing = db.scalar(select(Dataset).where(Dataset.name == clean_name))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Dataset with name '{clean_name}' already exists.",
        )

    ohlcv_bytes = await file.read()
    if not ohlcv_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded OHLCV CSV file is empty.",
        )
    try:
        ohlcv_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"OHLCV CSV file must be valid UTF-8: {exc}",
        ) from exc

    uni_bytes: bytes | None = None
    if universe_file is not None:
        uni_bytes = await universe_file.read()
        if uni_bytes:
            try:
                uni_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Universe CSV file must be valid UTF-8: {exc}",
                ) from exc
        else:
            uni_bytes = None

    settings = get_settings()
    res_root = settings.resources_path
    uploads_root = (res_root / "datasets" / "uploads").resolve()
    uploads_root.mkdir(parents=True, exist_ok=True)

    safe_slug = re.sub(r"[^A-Za-z0-9_-]+", "_", clean_name).strip("_-")[:48] or "dataset"
    target_dir = (uploads_root / f"{safe_slug}_{uuid.uuid4().hex[:8]}").resolve()
    if not target_dir.is_relative_to(uploads_root):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid dataset upload target path.",
        )

    target_dir.mkdir(parents=True, exist_ok=True)
    ohlcv_path = target_dir / "ohlcv.csv"
    uni_path = target_dir / "universe.csv"

    try:
        ohlcv_path.write_bytes(ohlcv_bytes)
        if uni_bytes is not None:
            uni_path.write_bytes(uni_bytes)

        bundle = load_dataset(
            ohlcv_source=ohlcv_path,
            universe_source=uni_path if uni_bytes is not None else None,
            asset_class=asset_class,
            name=clean_name,
        )
    except DataValidationError as exc:
        shutil.rmtree(target_dir, ignore_errors=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid CSV schema: {exc}",
        ) from exc
    except Exception as exc:
        shutil.rmtree(target_dir, ignore_errors=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to parse uploaded dataset: {exc}",
        ) from exc

    rel_ohlcv = ohlcv_path.relative_to(res_root).as_posix()
    rel_uni = uni_path.relative_to(res_root).as_posix() if uni_bytes is not None else None
    ts = bundle.timestamps
    date_start = ts[0].date().isoformat() if len(ts) > 0 else ""
    date_end = ts[-1].date().isoformat() if len(ts) > 0 else ""

    dataset = Dataset(
        name=clean_name,
        asset_class=bundle.asset_class.value,
        annualization_factor=int(bundle.annualization_factor),
        file_path=rel_ohlcv,
        universe_path=rel_uni,
        n_assets=int(bundle.n_assets),
        n_bars=int(bundle.n_bars),
        delisted_count=int(bundle.delisted_count),
        date_start=date_start,
        date_end=date_end,
        sha256=bundle.checksum,
    )
    db.add(dataset)
    db.commit()
    db.refresh(dataset)
    return DatasetOut.model_validate(dataset)


@router.get("/strategies", response_model=list[StrategyOut])
def list_strategies(db: Session = Depends(get_db)) -> list[StrategyOut]:
    """List all built-in and custom strategies."""
    rows = db.scalars(select(Strategy).order_by(Strategy.created_at.desc(), Strategy.name.asc())).all()
    return [StrategyOut.model_validate(row) for row in rows]


@router.post("/strategies", response_model=StrategyOut, status_code=status.HTTP_201_CREATED)
def create_strategy(
    payload: StrategyCreate,
    db: Session = Depends(get_db),
) -> StrategyOut:
    """Validate Python syntax and register a custom strategy."""
    clean_name = payload.name.strip()
    if not clean_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Strategy name cannot be blank.",
        )

    try:
        ast.parse(payload.code)
    except SyntaxError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Python syntax error at line {exc.lineno}: {exc.msg}",
        ) from exc

    existing = db.scalar(select(Strategy).where(Strategy.name == clean_name))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Strategy with name '{clean_name}' already exists.",
        )

    code_sha256 = hashlib.sha256(payload.code.encode("utf-8")).hexdigest()
    strategy = Strategy(
        name=clean_name,
        description=payload.description.strip(),
        code=payload.code,
        code_sha256=code_sha256,
        strategy_type="custom",
        default_params=sanitize_json(payload.default_params),
    )
    db.add(strategy)
    db.commit()
    db.refresh(strategy)
    return StrategyOut.model_validate(strategy)


@router.post("/audits", response_model=AuditRunSummary, status_code=status.HTTP_202_ACCEPTED)
def launch_audit(
    payload: AuditCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> AuditRunSummary:
    """Create a PENDING audit run and enqueue BackgroundTasks execution."""
    strategy = db.scalar(select(Strategy).where(Strategy.id == payload.strategy_id))
    if strategy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Strategy '{payload.strategy_id}' not found.",
        )

    dataset = db.scalar(select(Dataset).where(Dataset.id == payload.dataset_id))
    if dataset is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Dataset '{payload.dataset_id}' not found.",
        )

    audit = AuditRun(
        strategy_id=strategy.id,
        dataset_id=dataset.id,
        status="PENDING",
        config=sanitize_json(payload.model_dump(mode="json")),
    )
    db.add(audit)
    db.commit()
    db.refresh(audit)

    session_factory = _session_factory_from_db(db)
    resources_dir = get_settings().resources_path
    background_tasks.add_task(execute_audit_job, audit.id, session_factory, resources_dir)

    return AuditRunSummary(
        id=audit.id,
        strategy_id=strategy.id,
        strategy_name=strategy.name,
        dataset_id=dataset.id,
        dataset_name=dataset.name,
        status="PENDING",
        verdict=None,
        error_message=None,
        created_at=audit.created_at,
        started_at=audit.started_at,
        completed_at=audit.completed_at,
    )


@router.get("/audits", response_model=list[AuditRunSummary])
def list_audits(
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[AuditRunSummary]:
    """List audit runs ordered newest first."""
    stmt = (
        select(AuditRun)
        .options(selectinload(AuditRun.strategy), selectinload(AuditRun.dataset))
        .order_by(desc(AuditRun.created_at))
        .limit(limit)
    )
    rows = db.scalars(stmt).all()
    return [_to_audit_summary(row) for row in rows]


@router.get("/audits/{audit_id}", response_model=AuditRunDetail)
def get_audit(audit_id: str, db: Session = Depends(get_db)) -> AuditRunDetail:
    """Poll status and full AuditReport detail for a single audit run."""
    stmt = (
        select(AuditRun)
        .options(
            selectinload(AuditRun.strategy),
            selectinload(AuditRun.dataset),
            selectinload(AuditRun.findings),
        )
        .where(AuditRun.id == audit_id)
    )
    audit = db.scalar(stmt)
    if audit is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audit run '{audit_id}' not found.",
        )

    sorted_findings = sorted(
        audit.findings,
        key=lambda f: (_SEVERITY_ORDER.get(f.severity, 9), f.category, f.rule_id),
    )
    summary = _to_audit_summary(audit)
    return AuditRunDetail(
        **summary.model_dump(),
        config=audit.config or {},
        report_json=audit.report_json,
        report_markdown=audit.report_markdown,
        findings=[FindingOut.model_validate(f) for f in sorted_findings],
    )


@router.get("/audits/{audit_id}/report")
def export_audit_report(
    audit_id: str,
    format: Literal["json", "markdown"] = Query(default="json"),
    db: Session = Depends(get_db),
) -> Response:
    """Export reproducible AuditReport as JSON or Markdown attachment."""
    audit = db.scalar(select(AuditRun).where(AuditRun.id == audit_id))
    if audit is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audit run '{audit_id}' not found.",
        )

    if audit.status != "COMPLETED" or audit.report_json is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Audit run '{audit_id}' is not completed yet (status={audit.status}).",
        )

    short_id = audit.id[:8]
    if format == "markdown":
        content = audit.report_markdown or ""
        return Response(
            content=content,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="quantcheck_audit_{short_id}.md"'
            },
        )

    clean_payload = sanitize_json(audit.report_json)
    return Response(
        content=json.dumps(clean_payload, indent=2, allow_nan=False),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="quantcheck_audit_{short_id}.json"'
        },
    )


@router.get("/audits/{audit_id}/graduation-bundle")
def export_graduation_bundle(
    audit_id: str,
    db: Session = Depends(get_db),
) -> Response:
    """Export a PaperTrade Arena graduation bundle (AuditReport + strategy code + params)."""
    audit = db.scalar(
        select(AuditRun)
        .options(selectinload(AuditRun.strategy))
        .where(AuditRun.id == audit_id)
    )
    if audit is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Audit run '{audit_id}' not found.",
        )

    if audit.status != "COMPLETED" or audit.report_json is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Audit run '{audit_id}' is not completed yet (status={audit.status}).",
        )

    strategy = audit.strategy
    bundle = sanitize_json(
        {
            "schema_version": "1.0.0",
            "audit_id": audit.id,
            "strategy_name": strategy.name if strategy is not None else "",
            "strategy_code": strategy.code if strategy is not None else "",
            "default_params": dict(strategy.default_params or {}) if strategy is not None else {},
            "verdict": audit.verdict,
            "audit_report": audit.report_json,
        }
    )
    short_id = audit.id[:8]
    return Response(
        content=json.dumps(bundle, indent=2, allow_nan=False),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="papertrade_bundle_{short_id}.json"'
        },
    )


@router.post("/benchmarks/run", response_model=BenchmarkRunOut, status_code=status.HTTP_202_ACCEPTED)
def run_benchmark(
    background_tasks: BackgroundTasks,
    payload: BenchmarkRequest = Body(default_factory=BenchmarkRequest),
    db: Session = Depends(get_db),
) -> BenchmarkRunOut:
    """Launch an asynchronous 18-strategy empirical benchmark run."""
    bench = BenchmarkRun(
        status="PENDING",
        seed=int(payload.seed),
        n_permutations=int(payload.n_permutations),
    )
    db.add(bench)
    db.commit()
    db.refresh(bench)

    session_factory = _session_factory_from_db(db)
    resources_dir = get_settings().resources_path
    background_tasks.add_task(execute_benchmark_job, bench.id, session_factory, resources_dir)

    return BenchmarkRunOut.model_validate(bench)


@router.get("/benchmarks/latest", response_model=BenchmarkRunOut)
def get_latest_benchmark(db: Session = Depends(get_db)) -> BenchmarkRunOut:
    """Fetch the latest completed (or currently active) benchmark run."""
    bench = db.scalar(
        select(BenchmarkRun)
        .where(BenchmarkRun.status.in_(["COMPLETED", "PENDING", "RUNNING"]))
        .order_by(desc(BenchmarkRun.created_at))
        .limit(1)
    )
    if bench is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No completed or active benchmark run found.",
        )
    return BenchmarkRunOut.model_validate(bench)


@router.get("/benchmarks/{benchmark_id}", response_model=BenchmarkRunOut)
def get_benchmark(benchmark_id: str, db: Session = Depends(get_db)) -> BenchmarkRunOut:
    """Poll status and results of a specific benchmark run."""
    bench = db.scalar(select(BenchmarkRun).where(BenchmarkRun.id == benchmark_id))
    if bench is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Benchmark run '{benchmark_id}' not found.",
        )
    return BenchmarkRunOut.model_validate(bench)
