"""地圖感知：目前位置（火車）與下一欄可走節點的類型／位置（base 1920x1080 座標）。

節點類型以範本辨識；沒有範本的類型（精英／商店／休息／Boss 等）暫時看不見，由呼叫端在「沒有可選節點」時停止。
下一欄 = 火車右側、最靠近火車那一欄（x 在最小 cx ±COLUMN_TOL 內）。"""
from __future__ import annotations

from dataclasses import dataclass

from limbus_auto.perception.view import View

# (節點類型, 範本 id, 門檻)。battle_lit 的亮起（可走）分數遠高於暗色（未到達）節點。
NODE_TEMPLATES = (
    ("battle", "map.node_battle_lit", 0.7),
    ("event", "map.node_event", 0.85),
    ("shop", "map.node_shop", 0.85),
)
MIN_DX = 150  # 火車中心右側至少這麼遠才算「下一步」
MAX_DY = 450
COLUMN_TOL = 120


@dataclass(frozen=True)
class MapNode:
    kind: str
    center: tuple[float, float]
    score: float


def train_center(view: View) -> tuple[float, float] | None:
    return view.anchor_center("map.train")


def next_nodes(view: View) -> tuple[tuple[float, float] | None, list[MapNode]]:
    """回傳 (火車中心, 下一欄節點們，由上而下)。看不到火車回 (None, [])。"""
    train = train_center(view)
    if train is None:
        return None, []
    found: list[MapNode] = []
    for kind, tid, thr in NODE_TEMPLATES:
        for m in view.find_all(tid, threshold=thr):
            cx, cy = m.center
            if cx - train[0] < MIN_DX or abs(cy - train[1]) > MAX_DY:
                continue
            found.append(MapNode(kind, (float(cx), float(cy)), m.score))
    if not found:
        return train, []
    left = min(n.center[0] for n in found)
    column = [n for n in found if n.center[0] - left <= COLUMN_TOL]
    return train, sorted(column, key=lambda n: n.center[1])
