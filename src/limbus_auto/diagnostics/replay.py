from __future__ import annotations

from pathlib import Path

import cv2

from limbus_auto.domain.actions import ActionIntent, ActionReceipt
from limbus_auto.platform.windows.capture import CaptureResult


class DirectoryCapture:
    """從 PNG 序列依檔名順序餵幀；用完回傳失敗 exhausted。"""

    def __init__(self, directory: Path | str) -> None:
        self._files = sorted(Path(directory).glob("*.png"))
        self._i = 0

    def capture(self) -> CaptureResult:
        if self._i >= len(self._files):
            return CaptureResult(False, None, "exhausted")
        path = self._files[self._i]
        self._i += 1
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None:
            return CaptureResult(False, None, f"unreadable: {path.name}")
        return CaptureResult(True, img)


class FakeInput:
    """記錄動作、不送出。同時實作 InputPort（記錄低階呼叫）。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.released = 0

    def move(self, screen_pt):
        self.calls.append(("move", screen_pt))

    def click(self, screen_pt):
        self.calls.append(("click", screen_pt))

    def press_key(self, key):
        self.calls.append(("key", key))

    def release_all(self):
        self.released += 1


class VirtualClock:
    """可手動推進的時鐘；sleep 只推進時間不真的等待。"""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    sleep = advance
