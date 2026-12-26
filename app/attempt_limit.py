"""导入密码尝试次数限制：防止对加密备份反复猜密码。

按客户端（IP）记录连续密码错误：
- 连续错误达到上限后进入冷却期，期间所有导入请求直接拒绝（429 + Retry-After）；
- 冷却期结束或密码正确（解密成功）后计数清零；
- 使用注入的单调时钟，测试中可替换，避免受系统时间跳变影响。
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable


class ImportPasswordLimiter:
    def __init__(
        self,
        max_attempts: int = 5,
        cooldown_seconds: int = 15 * 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_attempts = max_attempts
        self.cooldown_seconds = cooldown_seconds
        self.clock = clock
        self._lock = threading.Lock()
        self._failures: dict[str, dict[str, float]] = {}

    def retry_after(self, key: str) -> int:
        """冷却中返回还需等待的秒数（向上取整），否则返回 0。"""
        with self._lock:
            state = self._failures.get(key)
            if not state:
                return 0
            locked_until = state.get("locked_until", 0.0)
            if not locked_until:
                return 0
            remaining = locked_until - self.clock()
            if remaining > 0:
                return max(1, math.ceil(remaining))
            # 冷却期已过：计数清零，允许重新尝试
            self._failures.pop(key, None)
            return 0

    def record_failure(self, key: str) -> tuple[int, int]:
        """记录一次密码错误。

        返回 `(剩余可试次数, 锁定秒数)`；达到上限时锁定，剩余次数为 0。
        """
        with self._lock:
            now = self.clock()
            state = self._failures.setdefault(key, {"count": 0.0, "locked_until": 0.0})
            state["count"] += 1
            if state["count"] >= self.max_attempts:
                state["locked_until"] = now + self.cooldown_seconds
                return 0, self.cooldown_seconds
            return self.max_attempts - int(state["count"]), 0

    def reset(self, key: str) -> None:
        """密码正确（解密成功）：清空该客户端的错误计数。"""
        with self._lock:
            self._failures.pop(key, None)
