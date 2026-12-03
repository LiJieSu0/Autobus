"""地圖選路：只從「已實作的節點類型」選（目前：戰鬥）。偏好 event=shop > normal > elite 作為同時存在
多種已實作類型時的順序；沒有已實作類型可選就 Stop(not_implemented:<看到的類型>)。
點節點後若出現 map.enter 就確認。後置條件：離開 map 場景。"""
from __future__ import annotations

from limbus_auto.config.schema import Settings
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.steps import Act, Expect, Stop, Wait
from limbus_auto.perception.map import MapNode, next_nodes
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, click_point

MAX_EMPTY_WAITS = 10
WAITS_BEFORE_DRAG = 4
MAX_DRAGS = 2
DRAG_START = (960.0, 800.0)  # 地圖空白處（火車下方、角色列上方）
DRAG_MAX_DY = 250.0
STABLE_PX = 6
IMPLEMENTED = frozenset({"battle", "shop", "event", "elite", "boss", "lit"})
# 偏好順序：map 節點類型 -> 優先序（小者優先）。event＝shop > 普通戰鬥。
# lit＝範本認不出、但外框亮起的可走節點（多半是圖示不同的戰鬥節點）：排在戰鬥之後、精英之前
PRIORITY = {"event": 0, "shop": 0, "battle": 1, "lit": 1.5, "elite": 2, "boss": 3}


def choose(nodes: list[MapNode]) -> MapNode | None:
    ok = [n for n in nodes if n.kind in IMPLEMENTED]
    if not ok:
        return None
    return min(ok, key=lambda n: (PRIORITY.get(n.kind, 9), n.center[1]))


class MapWorkflow:
    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or Settings()
        self.on_resume()

    def on_resume(self) -> None:
        self._last_pick: tuple[float, float] | None = None
        self._empty_waits = 0
        self._drags = 0

    def step(self, view: View):
        if view.scene != "map":
            return Stop(TerminationReason.UNKNOWN, f"map_unexpected_scene:{view.scene}")
        enter = click_anchor(view, "map.enter", "map:enter_confirm",
                             Expect(check=lambda v: v.scene != "map" or not v.has("map.enter"), timeout=8.0,
                                    description="map_enter->next"))
        if enter:
            return enter
        train, nodes = next_nodes(view)
        if train is None:
            return Wait("map_train_not_found", 1.0)
        pick = choose(nodes)
        if pick is None and self._empty_waits >= WAITS_BEFORE_DRAG and self._drags < MAX_DRAGS:
            # 下一步節點被 HUD 遮住或在畫面外：把地圖拖到讓火車回到垂直中央（不亂拖：最多 MAX_DRAGS 次）
            self._drags += 1
            self._empty_waits = 0
            dy = max(-DRAG_MAX_DY, min(DRAG_MAX_DY, 540.0 - train[1]))
            if abs(dy) >= 40:
                end = (DRAG_START[0], DRAG_START[1] + dy)
                return Act(ActionKind.DRAG, f"map:pan_to_center dy={dy:.0f}",
                           Expect(check=lambda v: True, timeout=1.0, description="map_pan"),
                           point=DRAG_START, point2=end, duration=0.6, retryable=False)
        if pick is None and not nodes and self._empty_waits < MAX_EMPTY_WAITS:
            self._empty_waits += 1  # 鏡頭捲動／淡入中看不到節點：等畫面穩定
            return Wait("map_settling", 0.7)
        if pick is not None:
            prev, self._last_pick = self._last_pick, pick.center
            if prev is None or abs(prev[0] - pick.center[0]) > STABLE_PX or abs(prev[1] - pick.center[1]) > STABLE_PX:
                return Wait("map_settling", 0.5)  # 連續兩幀位置相同才點（避免鏡頭移動中點錯）
        if pick is None:
            kinds = sorted({n.kind for n in nodes}) or ["unknown"]
            return Stop(TerminationReason.UNKNOWN, f"not_implemented:{'+'.join(kinds)}")
        self._empty_waits = self._drags = 0  # 同一實例跨節點共用：等待／拖曳預算按節點重算
        return click_point(
            pick.center, f"map:{pick.kind}@{pick.center} of {[n.kind for n in nodes]}",
            Expect(check=lambda v: v.scene != "map" or v.has("map.enter"), timeout=8.0,
                   description="map_node->next_or_enter"),
        )
