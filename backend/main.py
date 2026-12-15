"""FastAPI ASGI entrypoint for QuantCheck."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from quantcheck.api.routes import router
from quantcheck.config import get_settings
from quantcheck.db import session as db_session
from quantcheck.db.seed import seed_builtin_data


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize DB tables and idempotently seed built-in datasets and strategies."""
    db_session.init_db()
    db = db_session.get_session_factory()()
    try:
        seed_builtin_data(db, resources_dir=get_settings().resources_path)
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    """Create and configure the QuantCheck FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title="QuantCheck API",
        version=settings.APP_VERSION,
        description="Deterministic Backtesting Red Team and Adversarial Strategy Auditor",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(router)
    return application


app = create_app()
