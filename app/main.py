"""FastAPI 应用入口：uvicorn app.main:app"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from fastapi import FastAPI

from models.db import Database

from . import __version__, errors
from .config import Settings
from .routers import health

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        app.state.db = Database(settings.db_path, embed_dim=settings.embed_dim)
        try:
            yield
        finally:
            app.state.db.close()

    app = FastAPI(title="TreeRing", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    errors.install(app)
    app.include_router(health.router)
    return app


app = create_app()
