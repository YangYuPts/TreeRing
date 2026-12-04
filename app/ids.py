"""ID 生成：UUID v7（按时间有序，利于索引）。"""

from __future__ import annotations

import os
import time
import uuid


def uuid7() -> str:
    """生成 UUID v7 字符串（毫秒时间戳 + 随机位）。"""
    ms = int(time.time() * 1000)
    rand = os.urandom(10)
    b = bytearray(16)
    b[0:6] = ms.to_bytes(6, "big")
    b[6] = (rand[0] & 0x0F) | 0x70  # version 7
    b[7] = rand[1]
    b[8] = (rand[2] & 0x3F) | 0x80  # variant 10xx
    b[9:16] = rand[3:10]
    return str(uuid.UUID(bytes=bytes(b)))
