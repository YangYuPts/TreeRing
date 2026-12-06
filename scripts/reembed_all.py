"""重算全部向量：切换 embedding 模型或维度后使用（P7：向量是可丢弃缓存）。

用法：
    uv run python scripts/reembed_all.py
    uv run python scripts/reembed_all.py --db ./data/life.db
    uv run python scripts/reembed_all.py --status   # 只看状态，不重算

输出刻意使用英文：Windows 中文控制台默认 GBK 代码页，中文日志会显示成乱码。
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

# 允许 `python scripts/reembed_all.py` 直接运行（sys.path[0] 是 scripts/）
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.bundle import build_bundle  # noqa: E402
from app.config import Settings  # noqa: E402
from app.settings_store import ConfigStore  # noqa: E402
from models.db import Database  # noqa: E402
from models.vector import pack, stats  # noqa: E402


def _print_status(db: Database, model: str | None, dim: int) -> dict:
    with db.read() as conn:
        info = stats(conn, model, dim)
    print(
        f"embedding model={model!r} dim={dim} "
        f"needs_reembed={info['needs_reembed']}"
    )
    for table, table_info in info["tables"].items():
        print(
            f"  {table}: model={table_info['model']!r} "
            f"dim={table_info['dim']} count={table_info['count']}"
        )
    return info


async def _run(db_path: Path | None, status_only: bool) -> int:
    settings = Settings()
    db = Database(db_path or settings.db_path, embed_dim=settings.embed_dim)
    try:
        store = ConfigStore(db, settings)
        cfg = store.effective()
        embedding = cfg.get("embedding") or {}
        dim = int(embedding["dim"])
        model = embedding.get("model")
        db.ensure_vec(dim, model)
        if not db.vector_enabled:
            print("[FAIL] sqlite-vec is not available", file=sys.stderr)
            return 1
        _print_status(db, model, dim)
        if status_only:
            return 0
        bundle = build_bundle(cfg, store, settings)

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
                print(f"[WARN] entry {row['id']}: {exc}", file=sys.stderr)

        for row in events:
            text = "\n".join(part for part in (row["title"], row["description"]) if part)
            try:
                vector = await bundle.embed(text)
                with db.write() as conn:
                    conn.execute("DELETE FROM vec_events WHERE event_id = ?", (row["id"],))
                    conn.execute(
                        "INSERT INTO vec_events (event_id, embedding) VALUES (?, ?)",
                        (row["id"], pack(vector)),
                    )
                done += 1
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"[WARN] event {row['id']}: {exc}", file=sys.stderr)

        print(
            f"reembedded {done} items (entries={len(entries)}, events={len(events)},"
            f" model={model!r}, dim={dim}), failed={failed}"
        )
        return 0 if failed == 0 else 1
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="recompute all vectors (P7)")
    parser.add_argument("--db", type=Path, default=None, help="database path (default DB_PATH)")
    parser.add_argument(
        "--status", action="store_true", help="only print vector cache status"
    )
    args = parser.parse_args()
    return asyncio.run(_run(args.db, args.status))


if __name__ == "__main__":
    raise SystemExit(main())
