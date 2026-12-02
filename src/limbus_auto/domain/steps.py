"""工作流對控制器的回應：Act（動作）／Wait（等待）／Stop（停止）／Finished（階段完成）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.states import TerminationReason


@dataclass(frozen=True)
class Expect:
    """後置條件：送出動作後，新幀必須滿足才算成功。scenes 為空表示不限場景；
    check 為額外判斷（吃 perception.view.View）。timeout 為虛擬時鐘秒數。"""

    scenes: frozenset[str] = frozenset()
    check: Callable[..., bool] | None = None
    timeout: float = 8.0
    description: str = ""


@dataclass(frozen=True)
class Act:
    kind: ActionKind
    reason: str
    expect: Expect = field(default_factory=Expect)
    point: tuple[float, float] | None = None
    key: str | None = None
    point2: tuple[float, float] | None = None  # DRAG 終點
    duration: float = 0.5
    retryable: bool = False  # 後置條件失敗時可否安全地重新決策（再送一次）


@dataclass(frozen=True)
class Wait:
    reason: str
    seconds: float = 1.0


@dataclass(frozen=True)
class Stop:
    reason: TerminationReason
    detail: str = ""


@dataclass(frozen=True)
class Finished:
    """工作流階段完成（例如第一場戰鬥結束）；控制器以 COMPLETED 結束。"""

    detail: str = ""


Step = Act | Wait | Stop | Finished
