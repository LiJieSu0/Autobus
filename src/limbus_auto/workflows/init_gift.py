"""開局飾品：選關鍵字組（依權重，預設充電）→ 選該組前 N 個預設飾品 → 確認。"""
from __future__ import annotations

import re

from limbus_auto.config.schema import Settings
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Stop
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, click_point, left_scene, stay_scene

GROUPS = ("burn", "bleed", "tremor", "rupture", "sinking", "poise", "charge", "slash", "pierce", "blunt")
# 推測值（尚未實機確認）：飾品列在確認鈕上方，沿用 AALC 的相對配置（確認鈕中心往上 490／330／170）。
GIFT_ROW_DY = (-490.0, -330.0, -170.0)


SELECT_COUNT_ROI = (1640, 845, 160, 70)  # 「Select 1/2」右側的 n/m（live init_gift_select_1of2_01，base）


def read_select_count(view: View) -> tuple[int, int] | None:
    """確認鈕上的「已選／可選」；讀不到回 None（沿用固定數量）。"""
    text = " ".join(l.text for l in view.ocr(SELECT_COUNT_ROI, 0.3))
    m = re.search(r"(\d)\s*/\s*(\d)", text)
    return (int(m.group(1)), int(m.group(2))) if m else None


def pick_group(view: View, weights: dict[str, int]) -> tuple[str | None, str]:
    """在畫面可見的關鍵字組中選權重最高者（同分依 GROUPS 順序）。回傳 (組名, 理由)。"""
    other = weights.get("other", 0)
    visible = [g for g in GROUPS if view.has(f"init_gift.{g}")]
    if not visible:
        return None, "no_group_visible"
    scored = sorted(((weights.get(g, other), -GROUPS.index(g), g) for g in visible), reverse=True)
    best = scored[0][2]
    return best, "weights=" + ",".join(f"{g}:{weights.get(g, other)}" for g in visible)


class InitGiftWorkflow:
    def __init__(self, settings: Settings | None = None, gifts_to_pick: int = 1) -> None:
        self._weights = (settings or Settings()).keyword_weights
        self._n = max(0, min(gifts_to_pick, len(GIFT_ROW_DY)))
        self.on_resume()

    def on_resume(self) -> None:
        self._group: str | None = None
        self._picked = 0

    def step(self, view: View):
        if view.scene != "init_gift":
            return Stop(TerminationReason.UNKNOWN, f"init_gift_unexpected_scene:{view.scene}")
        if self._group is None:
            group, why = pick_group(view, self._weights)
            if group is None:
                return Stop(TerminationReason.UNKNOWN, "init_gift_group_not_found")
            self._group = group
            return click_anchor(view, f"init_gift.{group}", f"init_gift:group_{group} ({why})",
                                stay_scene("init_gift", description=f"group_{group}_clicked"))
        confirm = view.anchor_center("init_gift.confirm")
        if confirm is None:
            return Stop(TerminationReason.UNKNOWN, "init_gift_confirm_not_found")
        count = read_select_count(view)
        if count is not None:
            # 星光（Star-shower 等）會讓可選數變 2 以上：照「Select n/m」選滿才確認（live run 5 只選 1 個就按 → 遊戲跳「尚未選完」）
            n, m = count
            self._picked = max(self._picked, n)  # 接管／重新觀察時：前 n 列已選，不要再點（再點會取消選取）
            if n < m and self._picked < len(GIFT_ROW_DY):
                dy = GIFT_ROW_DY[self._picked]
                self._picked += 1
                return click_point((confirm[0], confirm[1] + dy), f"init_gift:gift_row_{self._picked} ({n}/{m})",
                                   stay_scene("init_gift", description=f"gift_{self._picked}_clicked"))
            if n < m:  # 三列都點過仍未選滿（點擊被動畫吃掉等）：不按確認（Codex 審查 #14）
                return Stop(TerminationReason.UNKNOWN, f"init_gift_count_short:{n}/{m}")
            return click_anchor(view, "init_gift.confirm", f"init_gift:confirm ({n}/{m})",
                                left_scene("init_gift", description="init_gift_confirm->next"))
        if self._picked < self._n:
            dy = GIFT_ROW_DY[self._picked]
            self._picked += 1
            return click_point((confirm[0], confirm[1] + dy), f"init_gift:gift_row_{self._picked}",
                               stay_scene("init_gift", description=f"gift_{self._picked}_clicked"))
        return click_anchor(view, "init_gift.confirm", "init_gift:confirm",
                            left_scene("init_gift", description="init_gift_confirm->next"))
