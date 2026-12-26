"""重算全部向量（P7：向量是可丢弃缓存）。

导入备份会清空向量表，随后由 main.py 调度这里的后台任务重建；
scripts/reembed_all.py 也复用这里的逻辑。
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from models.vector import pack

if TYPE_CHECKING:
    from ai.bundle import ProviderBundle
    from models.db import Database

log = logging.getLogger("treering.reembed")


async def reembed_all(
    db: Database,
    bundle: ProviderBundle,
    *,
    on_error: Any = None,
) -> dict[str, int]:
    """重算 entries 与 events 的向量；单条失败继续，最后返回统计。"""
    with db.read() as conn:
        entries = conn.execute(
            "SELECT id, content FROM entries WHERE deleted_at IS NULL"
        ).fetchall()
        events = conn.execute(
            "SELECT id, title, description FROM events"
            " WHERE status NOT IN ('deleted', 'merged')"
        ).fetchall()

    done = 0
    failed = 0
    for row in entries:
        try:
            vector = await bundle.embed(row["content"])
            with db.write() as conn:
                conn.execute(
                    "DELETE FROM vec_entries WHERE entry_id = ?", (row["id"],)
                )
                conn.execute(
                    "INSERT INTO vec_entries (entry_id, embedding) VALUES (?, ?)",
                    (row["id"], pack(vector)),
                )
            done += 1
        except Exception as exc:  # noqa: BLE001 - 单条失败继续，最后统一报告
            failed += 1
            if on_error is not None:
                on_error(f"entry {row['id']}: {exc}")

    for row in events:
        text = "\n".join(part for part in (row["title"], row["description"]) if part)
        try:
            vector = await bundle.embed(text)
            with db.write() as conn:
                conn.execute(
                    "DELETE FROM vec_events WHERE event_id = ?", (row["id"],)
                )
                conn.execute(
                    "INSERT INTO vec_events (event_id, embedding) VALUES (?, ?)",
                    (row["id"], pack(vector)),
                )
            done += 1
        except Exception as exc:  # noqa: BLE001
            failed += 1
            if on_error is not None:
                on_error(f"event {row['id']}: {exc}")

    return {
        "entries": len(entries),
        "events": len(events),
        "embedded": done,
        "failed": failed,
    }


async def _run(app: Any) -> dict[str, int] | None:
    try:
        result = await reembed_all(app.state.db, app.state.bundle)
        log.info("后台重嵌入完成：%s", result)
        return result
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 - 后台任务不能把进程带崩
        log.exception("后台重嵌入失败")
        return None


def schedule_reembed(app: Any) -> asyncio.Task:
    """调度后台重嵌入；若上一次还没跑完先取消它（新导入的数据才是最新的）。"""
    previous = getattr(app.state, "reembed_task", None)
    if previous is not None and not previous.done():
        previous.cancel()
    task = asyncio.create_task(_run(app))
    app.state.reembed_task = task
    return task
