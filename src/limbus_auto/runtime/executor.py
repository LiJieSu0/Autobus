from __future__ import annotations

import time
from typing import Callable

from limbus_auto.domain.actions import ActionIntent, ActionKind, ActionReceipt
from limbus_auto.imaging.frame import BASE_H, BASE_W
from limbus_auto.runtime.cancellation import CancellationToken
from limbus_auto.runtime.ports import InputPort, WindowPort


class ActionRejected(Exception):
    """送出前核驗失敗；reason 為機器可讀代碼。"""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


class ActionExecutor:
    """唯一動作入口：送出前核驗停止閘門、前景視窗、幾何版本、期限。"""

    def __init__(
        self,
        input_port: InputPort,
        window: WindowPort,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._input = input_port
        self._window = window
        self._clock = clock

    def execute(self, intent: ActionIntent, cancel: CancellationToken) -> ActionReceipt:
        self._verify(intent, cancel)
        if intent.kind is ActionKind.KEY:
            self._input.press_key(intent.key)
        else:
            screen_pt = self._to_screen(intent)
            if intent.kind is ActionKind.MOVE:
                self._input.move(screen_pt)
            else:
                self._input.click(screen_pt)
        return ActionReceipt(intent=intent, sent_at=self._clock())

    def _verify(self, intent: ActionIntent, cancel: CancellationToken) -> None:
        if cancel.cancelled:
            raise ActionRejected("stopped", cancel.reason)
        if intent.deadline is not None and self._clock() > intent.deadline:
            raise ActionRejected("expired")
        if intent.geometry_version != self._window.geometry_version():
            raise ActionRejected("geometry_changed")
        if not self._window.is_foreground():
            raise ActionRejected("not_foreground")
        if intent.kind is ActionKind.KEY and not intent.key:
            raise ActionRejected("invalid_intent", "key missing")
        if intent.kind is not ActionKind.KEY and intent.point is None:
            raise ActionRejected("invalid_intent", "point missing")

    def _to_screen(self, intent: ActionIntent) -> tuple[int, int]:
        g = self._window.geometry()
        bx, by = intent.point
        return (
            round(g.left + bx * g.width / BASE_W),
            round(g.top + by * g.height / BASE_H),
        )
