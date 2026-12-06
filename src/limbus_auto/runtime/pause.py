from __future__ import annotations

import threading
import time
from typing import Callable

from limbus_auto.runtime.ports import InputPort


class PauseController:
    """使用者接管 -> 暫停；只能由外部 resume() 恢復（GUI「繼續」按鈕）。

    takeover() 只設旗標，不在此釋放輸入：它從 LL hook 回呼執行，若在 hook 內呼叫
    SendInput 會因 hook 執行緒無法回圈派送而死鎖，整個系統滑鼠／鍵盤會凍結。持有中的
    按鍵由進行中指令的 guard 中止與 finally 釋放（dispatcher worker 執行緒）。恢復後
    generation 遞增，控制器據此重新觀察、重置工作流，不從中斷的步驟續做。"""

    def __init__(self, input_port: InputPort, clock: Callable[[], float] = time.monotonic) -> None:
        self._input = input_port
        self._clock = clock
        self._lock = threading.Lock()
        self._paused = False
        self._reason = ""
        self._generation = 0
        self._last_takeover_at = 0.0

    @property
    def paused(self) -> bool:
        with self._lock:
            return self._paused

    @property
    def reason(self) -> str:
        with self._lock:
            return self._reason

    @property
    def generation(self) -> int:
        with self._lock:
            return self._generation

    @property
    def last_takeover_at(self) -> float:
        return self._last_takeover_at

    def takeover(self, event: object = None) -> None:
        """可直接當 HotkeyService 的 on_takeover。hook 執行緒呼叫，絕不可阻塞。"""
        source = getattr(event, "source", "") or "takeover"
        now = self._clock()
        # 純屬性寫入，不拿鎖、不做 I/O：LL hook 回呼最優先是快返，避免卡住系統滑鼠鍵盤。
        self._last_takeover_at = now
        self._reason = f"user_takeover:{source}"
        self._paused = True

    def resume(self) -> None:
        with self._lock:
            if not self._paused:
                return
            self._paused = False
            self._reason = ""
            self._generation += 1

    def auto_resume(self, idle_sec: float, now: float) -> bool:
        """真人輸入停止夠久後自動恢復；回傳是否有恢復。"""
        with self._lock:
            if not self._paused:
                return False
            if (now - self._last_takeover_at) < idle_sec:
                return False
            self._paused = False
            self._reason = ""
            self._generation += 1
            return True
