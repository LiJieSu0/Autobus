from __future__ import annotations

import threading

from limbus_auto.runtime.ports import InputPort


class PauseController:
    """使用者接管 -> 暫停。暫停時釋放本工具持有的輸入；只能由外部 resume() 恢復
    （GUI「繼續」按鈕）。恢復後 generation 遞增，控制器據此重新觀察、重置工作流，
    不從中斷的步驟繼續。派送執行緒是同步送出（沒有積壓佇列），因此「清空佇列」＝
    暫停後控制器不再送任何新動作。"""

    def __init__(self, input_port: InputPort) -> None:
        self._input = input_port
        self._lock = threading.Lock()
        self._paused = False
        self._reason = ""
        self._generation = 0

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

    def takeover(self, event: object = None) -> None:
        """可直接當 HotkeyService 的 on_takeover。"""
        source = getattr(event, "source", "") or "takeover"
        with self._lock:
            self._paused = True
            self._reason = f"user_takeover:{source}"
        self._input.release_all()

    def resume(self) -> None:
        with self._lock:
            if not self._paused:
                return
            self._paused = False
            self._reason = ""
            self._generation += 1
