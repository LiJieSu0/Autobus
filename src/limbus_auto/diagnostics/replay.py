from __future__ import annotations

import json
from pathlib import Path

from limbus_auto.imaging.imageio import read_image
from limbus_auto.platform.windows.capture import CaptureResult


class DirectoryCapture:
    """依 manifest.json 的幀清單（trace dump 目錄）餵幀；沒有 manifest 時依檔名順序讀 *.png。
    用完回傳失敗 exhausted。"""

    def __init__(self, directory: Path | str) -> None:
        root = Path(directory)
        manifest = root / "manifest.json"
        if manifest.exists():
            names = json.loads(manifest.read_text(encoding="utf-8"))["frames"]
            self._files = [root / n for n in names]
        else:
            self._files = sorted(root.glob("*.png"))
        self._i = 0

    def capture(self) -> CaptureResult:
        if self._i >= len(self._files):
            return CaptureResult(False, None, "exhausted")
        path = self._files[self._i]
        self._i += 1
        img = read_image(path)
        if img is None:
            return CaptureResult(False, None, f"unreadable: {path.name}")
        return CaptureResult(True, img)


class FakeInput:
    """記錄動作、不送出。實作 InputPort；guard 會被呼叫，行為與真實派送一致。"""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.released = 0
        self.halted = 0

    def move(self, screen_pt, guard=None):
        if guard:
            guard()
        self.calls.append(("move", screen_pt))

    def click(self, screen_pt, guard=None):
        if guard:
            guard()
        self.calls.append(("click", screen_pt))

    def press_key(self, key, guard=None):
        if guard:
            guard()
        self.calls.append(("key", key))

    def drag(self, start, end, duration, guard=None):
        if guard:
            guard()
        self.calls.append(("drag", start, end, duration))

    def halt(self):
        self.halted += 1
        return ()

    def release_all(self):
        self.released += 1
        return ()


class VirtualClock:
    """可手動推進的時鐘；sleep 只推進時間不真的等待。"""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    sleep = advance
