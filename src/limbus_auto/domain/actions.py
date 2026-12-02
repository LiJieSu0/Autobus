from dataclasses import dataclass
from enum import Enum


class ActionKind(str, Enum):
    CLICK = "click"
    MOVE = "move"
    KEY = "key"
    DRAG = "drag"


ALLOWED_KEYS = frozenset({"p", "enter"})


@dataclass(frozen=True)
class ActionIntent:
    """動作意圖。座標為 base(1920x1080) 座標；geometry_version（與選填的 generation）
    必須與目前視窗快照一致才會送出。"""

    kind: ActionKind
    source_frame_id: int
    geometry_version: int
    point: tuple[float, float] | None = None
    key: str | None = None  # "p" | "enter"
    deadline: float | None = None  # 單調時間，超過就拒絕
    precondition: str = ""
    postcondition: str = ""
    retryable: bool = False
    generation: int | None = None
    point2: tuple[float, float] | None = None  # DRAG 終點（base 座標）
    duration: float = 0.5  # DRAG 總時間（秒）


@dataclass(frozen=True)
class ActionReceipt:
    """只代表輸入已送出，不代表遊戲已接受。"""

    intent: ActionIntent
    sent_at: float
