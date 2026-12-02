"""控制器／工作流測試的共用假件：假視窗、假截圖、腳本化感測器、虛擬時鐘組裝。"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from limbus_auto.diagnostics.replay import FakeInput, VirtualClock
from limbus_auto.diagnostics.trace import Trace
from limbus_auto.domain.models import FrameRef, Observation
from limbus_auto.imaging.frame import ClientGeometry, WindowSnapshot
from limbus_auto.platform.windows.capture import CaptureResult
from limbus_auto.runtime.cancellation import CancellationToken
from limbus_auto.runtime.controller import Controller, ControllerConfig
from limbus_auto.runtime.executor import ActionExecutor

BLACK = np.zeros((1080, 1920, 3), np.uint8)
ORANGE = (0, 140, 255)  # BGR，HSV 約 (16, 255, 255)


def with_team_highlight(img: np.ndarray, slot: int) -> np.ndarray:
    """在選隊清單第 slot 格畫上橘色選取框（模擬遊戲的選中狀態）。"""
    from limbus_auto.workflows.entry import TEAM_SLOT_HALF, team_slot_point

    out = img.copy()
    cx, cy = (int(round(v)) for v in team_slot_point(slot))
    hw, hh = TEAM_SLOT_HALF
    out[cy - hh:cy + hh, cx - hw:cx - hw + 6] = ORANGE
    out[cy - hh:cy + hh, cx + hw - 6:cx + hw] = ORANGE
    out[cy - hh:cy - hh + 4, cx - hw:cx + hw] = ORANGE
    out[cy + hh - 4:cy + hh, cx - hw:cx + hw] = ORANGE
    return out


class FakeWindow:
    def __init__(self) -> None:
        self._snap = WindowSnapshot(0, 0, ClientGeometry(0, 0, 1920, 1080), 0)

    def snapshot(self):
        return self._snap

    def is_foreground(self) -> bool:
        return True


class CountingCapture:
    """預設回傳黑畫面（內容無關，場景由 ScriptedSensor 決定）；images 可依第幾次截圖（1 起算）指定畫面。"""

    def __init__(self, hook=None, images: dict[int, np.ndarray] | None = None) -> None:
        self.count = 0
        self._hook = hook
        self._images = images or {}

    def capture(self) -> CaptureResult:
        self.count += 1
        if self._hook:
            self._hook(self.count)
        return CaptureResult(True, self._images.get(self.count, BLACK))


def hit(anchor: str, x=100, y=100, w=40, h=20) -> dict:
    return {"anchor": anchor, "box": [x, y, w, h], "score": 1.0, "scale": 1.0}


class ScriptedSensor:
    """依序回應腳本：每次 observe 吃一項 (scene, {anchor: box})；腳本用完後重複最後一項
    （repeat_last=False 則丟 AssertionError）。find() 只看目前這一項的錨點。"""

    def __init__(self, script, repeat_last=True) -> None:
        self._script = list(script)
        self._i = 0
        self._repeat = repeat_last
        self._anchors: dict[str, tuple] = {}
        self.observed: list[str] = []

    def observe(self, ctx) -> Observation:
        if self._i < len(self._script):
            item = self._script[self._i]
            self._i += 1
        elif self._repeat:
            item = self._script[-1]
        else:
            raise AssertionError("script exhausted")
        scene, anchors = item if isinstance(item, tuple) else (item, {})
        self._anchors = {k: tuple(v) for k, v in anchors.items()}
        self.observed.append(scene)
        hits = {scene: [hit(a, *box) for a, box in anchors.items()]} if scene != "unknown" else {}
        ref = FrameRef(ctx.frame.frame_id, ctx.frame.geometry_version)
        return Observation(ref, scene, (), {"hits": hits, "ambiguous": False})

    def find(self, ctx, anchor_id):
        from limbus_auto.imaging.templates import Match

        box = self._anchors.get(anchor_id)
        return None if box is None else Match(anchor_id, box, 1.0)


class Rig:
    def __init__(self, tmp_path: Path, capture, sensor, sleeper=None, notifier=None, config=None, progress=None):
        self.clock = VirtualClock()
        self.input = FakeInput()
        self.cancel = CancellationToken()
        self.trace = Trace("t", tmp_path / "traces", clock=self.clock)
        self.capture = capture
        self.sleeps = 0

        def virtual_sleeper(seconds, cancel):
            self.sleeps += 1
            self.clock.advance(seconds)
            return cancel.cancelled

        self.vsleep = virtual_sleeper
        self.controller = Controller(
            capture=capture, sensor=sensor,
            executor=ActionExecutor(self.input, FakeWindow(), clock=self.clock),
            input_port=self.input, cancel=self.cancel, trace=self.trace, clock=self.clock,
            sleeper=sleeper(self) if sleeper else virtual_sleeper,
            notifier=notifier, config=config or ControllerConfig(), progress=progress,
        )

    def run(self, workflow):
        return self.controller.run(workflow)

    @property
    def sent(self) -> list[tuple]:
        return self.input.calls


def keys(rig: Rig) -> list[str]:
    return [c[1] for c in rig.sent if c[0] == "key"]
