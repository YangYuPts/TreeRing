"""FastAPI 应用入口：uvicorn app.main:app"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ai.bundle import build_bundle
from app import trash as trash_service
from app.settings_store import ConfigStore
from models.db import Database
from pipeline.worker import PipelineWorker

from . import __version__, errors
from .config import Settings
from .routers import (
    chapters,
    chat,
    data,
    entries,
    events,
    health,
    links,
    meta,
    search,
    tasks,
    timeline,
    topics,
)
from .routers import settings as settings_api
from .routers import trash as trash_api

log = logging.getLogger("treering.main")

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

STATIC_DIR = Path(__file__).resolve().parent / "static"

PURGE_INTERVAL_SECONDS = 3600


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        db = Database(settings.db_path, embed_dim=settings.embed_dim)
        store = ConfigStore(db, settings)
        cfg = store.effective()
        tz_name = cfg["ui"].get("timezone") or "Asia/Shanghai"
        db.ensure_vec(cfg["embedding"]["dim"], cfg["embedding"].get("model"))
        if db.vector_rebuilt:
            log.warning(
                "向量缓存已按新模型/维度重建，旧向量已清空；"
                "请运行 `uv run python scripts/reembed_all.py` 重新生成，"
                "否则语义检索暂时为空（P7：向量是可丢弃缓存）。"
            )
        bundle = build_bundle(cfg, store, settings)
        worker = PipelineWorker(db, bundle, tz_name=tz_name)
        await worker.start()
        app.state.db = db
        app.state.store = store
        app.state.bundle = bundle
        app.state.worker = worker

        async def _purge_loop() -> None:
            """每小时清一次过期回收站内容；保留天数来自设置。"""
            while True:
                try:
                    trash_service.purge_expired(
                        db, trash_service.retention_days(store)
                    )
                except Exception:  # noqa: BLE001 - 后台任务不能把进程带崩
                    logging.getLogger("treering").exception("回收站自动清理失败")
                await asyncio.sleep(PURGE_INTERVAL_SECONDS)

        # 启动时先清一次，避免停机期间堆积
        try:
            trash_service.purge_expired(db, trash_service.retention_days(store))
        except Exception:  # noqa: BLE001
            logging.getLogger("treering").exception("回收站启动清理失败")
        purge_task = asyncio.create_task(_purge_loop())
        try:
            yield
        finally:
            purge_task.cancel()
            reembed_task = getattr(application.state, "reembed_task", None)
            if reembed_task is not None and not reembed_task.done():
                reembed_task.cancel()
                await asyncio.gather(reembed_task, return_exceptions=True)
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
        trash_api.router,
        tasks.router,
        links.router,
        topics.router,
        data.router,
    ):
        app.include_router(router)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def chat_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "chat.html")

    @app.get("/timeline", include_in_schema=False)
    def timeline_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/settings", include_in_schema=False)
    def settings_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "settings.html")

    @app.get("/trash", include_in_schema=False)
    def trash_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "trash.html")

    @app.get("/chapter", include_in_schema=False)
    def chapter_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "chapter.html")

    @app.get("/topics", include_in_schema=False)
    def topics_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "topics.html")

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def web_manifest() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "manifest.webmanifest",
            media_type="application/manifest+json",
        )

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "sw.js",
            media_type="application/javascript",
            headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
        )

    return app


app = create_app()
