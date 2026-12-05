"""FastAPI 应用入口：uvicorn app.main:app"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ai.provider import get_provider
from models.db import Database
from pipeline.worker import PipelineWorker

from . import __version__, errors
from .config import Settings
from .routers import entries, events, health, meta, tasks, timeline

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
        provider = get_provider(settings)
        worker = PipelineWorker(db, provider)
        await worker.start()
        app.state.db = db
        app.state.provider = provider
        app.state.worker = worker
        try:
            yield
        finally:
            await worker.stop()
            db.close()

    app = FastAPI(title="TreeRing", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    errors.install(app)
    for router in (health.router, meta.router, entries.router, events.router,
                   timeline.router, tasks.router):
        app.include_router(router)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
