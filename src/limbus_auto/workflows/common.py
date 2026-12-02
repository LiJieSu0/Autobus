from __future__ import annotations

from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Act, Expect, Stop
from limbus_auto.perception.view import View


def click_anchor(
    view: View,
    anchor_id: str,
    reason: str,
    expect: Expect,
    retryable: bool = True,
) -> Act | None:
    """點錨點命中框的中心（座標有辨識證據，不是猜的）；找不到回 None。"""
    pt = view.anchor_center(anchor_id)
    if pt is None:
        return None
    return Act(ActionKind.CLICK, reason, expect, point=pt, retryable=retryable)


def click_point(pt: tuple[float, float], reason: str, expect: Expect, retryable: bool = True) -> Act:
    return Act(ActionKind.CLICK, reason, expect, point=pt, retryable=retryable)


def left_scene(*scenes: str, timeout: float = 8.0, description: str = "") -> Expect:
    """後置條件：離開指定場景（任何其他場景皆可，含 loading）。"""
    gone = frozenset(scenes)
    return Expect(check=lambda v: v.scene not in gone, timeout=timeout,
                  description=description or f"left:{'|'.join(scenes)}")


def stay_scene(*scenes: str, timeout: float = 3.0, description: str = "") -> Expect:
    return Expect(scenes=frozenset(scenes), timeout=timeout,
                  description=description or f"stay:{'|'.join(scenes)}")


def not_implemented(scene: str) -> Stop:
    return Stop(TerminationReason.UNKNOWN, f"not_implemented:{scene}")
