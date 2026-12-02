"""主題包選擇（最小版）：把選中的卡片從中心往下拖曳（遊戲提示 "Select a Pack And Pull"）。

目前不做 OCR 卡名（感測器未啟用 OCR）：names 為空時選最左邊那張。傳入卡名時依白名單優先、黑名單排除。
卡片位置為 live 2026-12-02 SELECT FLOOR 1 THEME PACK 畫面量得（1920 基準）。"Refresh" 絕不點。"""
from __future__ import annotations

from limbus_auto.config.schema import Settings
from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Act, Stop
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import left_scene

CARD_CENTERS = ((640.0, 530.0), (960.0, 530.0), (1275.0, 530.0))
DRAG_DY = 350.0
DRAG_SECONDS = 0.5


def pick_pack(names: list[str] | None, whitelist: list[str], blacklist: list[str]) -> tuple[int | None, str]:
    """回傳 (卡片索引, 理由)；全被黑名單排除回 (None, ...)。"""
    if not names:
        return 0, "no_names_leftmost"
    low_black = {b.lower() for b in blacklist}
    low_white = [w.lower() for w in whitelist]
    allowed = [i for i, n in enumerate(names) if n.lower() not in low_black]
    if not allowed:
        return None, "all_blacklisted"
    for i in allowed:
        if names[i].lower() in low_white:
            return i, f"whitelist:{names[i]}"
    return allowed[0], f"leftmost_allowed:{names[allowed[0]]}"


class ThemePackWorkflow:
    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or Settings()

    def on_resume(self) -> None:
        pass

    def step(self, view: View):
        if view.scene != "theme_pack":
            return Stop(TerminationReason.UNKNOWN, f"theme_pack_unexpected_scene:{view.scene}")
        idx, why = pick_pack(None, self._s.theme_whitelist, self._s.theme_blacklist)
        if idx is None:
            return Stop(TerminationReason.UNKNOWN, f"theme_pack:{why}")
        x, y = CARD_CENTERS[idx]
        return Act(
            ActionKind.DRAG, f"theme_pack:drag_card_{idx + 1} ({why})",
            left_scene("theme_pack", timeout=10.0, description="theme_pack_drag->next"),
            point=(x, y), point2=(x, y + DRAG_DY), duration=DRAG_SECONDS, retryable=True,
        )
