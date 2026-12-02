"""開局飾品：選關鍵字組（依權重，預設充電）→ 選該組前 N 個預設飾品 → 確認。"""
from __future__ import annotations

from limbus_auto.config.schema import Settings
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Stop
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, click_point, left_scene, stay_scene

GROUPS = ("burn", "bleed", "tremor", "rupture", "sinking", "poise", "charge", "slash", "pierce", "blunt")
# 推測值（尚未實機確認）：飾品列在確認鈕上方，沿用 AALC 的相對配置（確認鈕中心往上 490／330／170）。
GIFT_ROW_DY = (-490.0, -330.0, -170.0)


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
        if self._picked < self._n:
            dy = GIFT_ROW_DY[self._picked]
            self._picked += 1
            return click_point((confirm[0], confirm[1] + dy), f"init_gift:gift_row_{self._picked}",
                               stay_scene("init_gift", description=f"gift_{self._picked}_clicked"))
        return click_anchor(view, "init_gift.confirm", "init_gift:confirm",
                            left_scene("init_gift", description="init_gift_confirm->next"))
