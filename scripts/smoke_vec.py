"""验证 sqlite-vec 在本机可用：建表 → 写入 → KNN 检索 → 删除重建（P7）。

用法：
    uv run python scripts/smoke_vec.py                # 用 EMBED_DIM（默认 4096）
    uv run python scripts/smoke_vec.py --dim 8        # 快速验证
    uv run python scripts/smoke_vec.py --db ./data/smoke.db   # 写到文件而不是内存

输出刻意使用英文：Windows 中文控制台默认 GBK 代码页，中文日志会显示成乱码。
"""

from __future__ import annotations

import argparse
import os
import random
import sqlite3
import struct
import sys

import sqlite_vec


def _serialize(vector: list[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def _load(conn: sqlite3.Connection) -> str:
    conn.enable_load_extension(True)
    try:
        sqlite_vec.load(conn)
    finally:
        conn.enable_load_extension(False)
    return str(conn.execute("select vec_version()").fetchone()[0])


def _create(conn: sqlite3.Connection, dim: int) -> None:
    conn.execute(
        "CREATE VIRTUAL TABLE IF NOT EXISTS vec_probe USING vec0("
        f"id TEXT PRIMARY KEY, embedding FLOAT[{dim}])"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="sqlite-vec smoke test")
    parser.add_argument(
        "--dim", type=int, default=int(os.getenv("EMBED_DIM", "4096")), help="vector dim"
    )
    parser.add_argument("--db", default=":memory:", help="database path (default in-memory)")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    try:
        version = _load(conn)
        print(f"[1/4] sqlite-vec {version} loaded (dim={args.dim})")

        _create(conn, args.dim)
        rng = random.Random(42)
        vectors = {
            f"v{index}": [rng.uniform(-1, 1) for _ in range(args.dim)] for index in range(5)
        }
        conn.executemany(
            "INSERT INTO vec_probe (id, embedding) VALUES (?, ?)",
            [(key, _serialize(value)) for key, value in vectors.items()],
        )
        print(f"[2/4] inserted {len(vectors)} vectors")

        query = vectors["v2"]
        rows = conn.execute(
            "SELECT id, distance FROM vec_probe WHERE embedding MATCH ?"
            " ORDER BY distance LIMIT 3",
            (_serialize(query),),
        ).fetchall()
        print(f"[3/4] KNN result: {[(row[0], round(row[1], 4)) for row in rows]}")
        if not rows or rows[0][0] != "v2" or rows[0][1] > 1e-6:
            print("[FAIL] nearest neighbour is not the vector itself", file=sys.stderr)
            return 1
        if rows[0][1] > rows[-1][1]:
            print("[FAIL] distances are not ascending", file=sys.stderr)
            return 1

        # P7：向量表是缓存，删除后可重建
        conn.execute("DROP TABLE vec_probe")
        _create(conn, args.dim)
        count = conn.execute("SELECT COUNT(*) FROM vec_probe").fetchone()[0]
        if count != 0:
            print("[FAIL] table is not empty after rebuild", file=sys.stderr)
            return 1
        print("[4/4] drop + recreate ok (P7: vectors are rebuildable)")

        print("PASS: sqlite-vec is ready")
        return 0
    except Exception as exc:  # noqa: BLE001 - 冒烟脚本需要给出明确失败
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
