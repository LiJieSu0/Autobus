from __future__ import annotations

import math
import time
from typing import Callable

from limbus_auto.domain.actions import ALLOWED_KEYS, ActionIntent, ActionKind, ActionReceipt
from limbus_auto.imaging.frame import BASE_H, BASE_W, WindowSnapshot
from limbus_auto.runtime.cancellation import CancellationToken
from limbus_auto.runtime.dispatcher import InputStopped
from limbus_auto.runtime.ports import InputPort, WindowPort


class ActionRejected(Exception):
    """送出前核驗失敗；reason 為機器可讀代碼。"""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


class ActionExecutor:
    """唯一動作入口。核驗：停止閘門、期限、視窗快照（generation／version）、前景。

    同一個快照同時用於驗證與座標轉換；派送執行緒取得派送權後，guard 會再核一次
    停止、版本與前景（OS 前景切換仍無法被 Python 完全消除：保證範圍是「送出前一刻」）。"""

    def __init__(
        self,
        input_port: InputPort,
        window: WindowPort,
        clock: Callable[[], float] = time.monotonic,
        paused: Callable[[], bool] = lambda: False,
    ) -> None:
        self._input = input_port
        self._window = window
        self._clock = clock
        self._paused = paused  # 使用者接管：guard 在每次 move／down 前都看（Codex 審查 #2）

    def execute(self, intent: ActionIntent, cancel: CancellationToken) -> ActionReceipt:
        kind = self._validate_shape(intent)
        snap = self._window.snapshot()
        self._verify(intent, snap, cancel)
        guard = lambda: self._verify(intent, self._window.snapshot(), cancel, expect=snap)  # noqa: E731
        try:
            if kind is ActionKind.KEY:
                self._input.press_key(intent.key, guard=guard)
            elif kind is ActionKind.DRAG:
                self._input.drag(self._to_screen(intent.point, snap), self._to_screen(intent.point2, snap),
                                 intent.duration, guard=guard)
            else:
                screen_pt = self._to_screen(intent.point, snap)
                if kind is ActionKind.MOVE:
                    self._input.move(screen_pt, guard=guard)
                else:
                    self._input.click(screen_pt, guard=guard)
        except InputStopped as e:
            raise ActionRejected("stopped", str(e)) from e
        except OSError as e:
            raise ActionRejected("send_failed", str(e)) from e
        return ActionReceipt(intent=intent, sent_at=self._clock())

    @staticmethod
    def _validate_shape(intent: ActionIntent) -> ActionKind:
        try:
            kind = ActionKind(intent.kind)
        except ValueError as e:
            raise ActionRejected("invalid_kind", repr(intent.kind)) from e
        if kind is ActionKind.KEY:
            if intent.key not in ALLOWED_KEYS:
                raise ActionRejected("invalid_intent", f"key {intent.key!r} not allowed")
            return kind
        ActionExecutor._check_point(intent.point)
        if kind is ActionKind.DRAG:
            ActionExecutor._check_point(intent.point2)
            if not (0 < intent.duration <= 3.0):
                raise ActionRejected("invalid_intent", f"drag duration out of range: {intent.duration}")
        return kind

    @staticmethod
    def _check_point(pt) -> None:
        if pt is None or len(pt) != 2:
            raise ActionRejected("invalid_intent", "point missing")
        try:
            x, y = float(pt[0]), float(pt[1])
        except (TypeError, ValueError) as e:
            raise ActionRejected("invalid_intent", "point not numeric") from e
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ActionRejected("invalid_intent", "point not finite")
        if not (0 <= x < BASE_W and 0 <= y < BASE_H):
            raise ActionRejected("invalid_intent", f"point out of base range: {pt}")

    def _verify(
        self,
        intent: ActionIntent,
        snap: WindowSnapshot,
        cancel: CancellationToken,
        expect: WindowSnapshot | None = None,
    ) -> None:
        if cancel.cancelled:
            raise ActionRejected("stopped", cancel.reason)
        if self._paused():
            raise ActionRejected("paused")
        if intent.deadline is not None and self._clock() > intent.deadline:
            raise ActionRejected("expired")
        if intent.geometry_version != snap.version or (
            intent.generation is not None and intent.generation != snap.generation
        ):
            raise ActionRejected("geometry_changed")
        if expect is not None and (snap.version != expect.version or snap.generation != expect.generation):
            raise ActionRejected("geometry_changed")
        if not self._window.is_foreground():
            raise ActionRejected("not_foreground")

    @staticmethod
    def _to_screen(point: tuple[float, float], snap: WindowSnapshot) -> tuple[int, int]:
        g = snap.geometry
        sx = round(g.left + point[0] * g.width / BASE_W)
        sy = round(g.top + point[1] * g.height / BASE_H)
        # 取整後夾回客戶區內
        return (
            min(max(sx, g.left), g.left + g.width - 1),
            min(max(sy, g.top), g.top + g.height - 1),
        )
