"""FastAPI 应用入口：uvicorn app.main:app"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ai.bundle import build_bundle
from app.settings_store import ConfigStore
from models.db import Database
from pipeline.worker import PipelineWorker

from . import __version__, errors
from .config import Settings
from .routers import (
    chapters,
    chat,
    entries,
    events,
    health,
    meta,
    search,
    tasks,
    timeline,
)
from .routers import settings as settings_api

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        db = Database(settings.db_path, embed_dim=settings.embed_dim)
        store = ConfigStore(db, settings)
        cfg = store.effective()
        db.ensure_vec(cfg["embedding"]["dim"])
        bundle = build_bundle(cfg, store.api_key(), settings)
        worker = PipelineWorker(db, bundle)
        await worker.start()
        app.state.db = db
        app.state.store = store
        app.state.bundle = bundle
        app.state.worker = worker
        try:
            yield
        finally:
            await worker.stop()
            db.close()

    app = FastAPI(title="TreeRing", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    errors.install(app)
    for router in (
        health.router,
        meta.router,
        settings_api.router,
        entries.router,
        events.router,
        timeline.router,
        chapters.router,
        chat.router,
        search.router,
        tasks.router,
    ):
        app.include_router(router)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/settings", include_in_schema=False)
    def settings_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "settings.html")

    return app


app = create_app()
