"""普通鏡牢頂層生命週期（M4a）：entry → init_gift →（未實作場景 Stop）→ battle。
until="first_battle"：第一場戰鬥結束即完成。"""
from __future__ import annotations

from limbus_auto.config.schema import Settings
from limbus_auto.domain.steps import Finished, Wait
from limbus_auto.perception.view import View
from limbus_auto.workflows.battle import BATTLE_SCENES, BattleWorkflow
from limbus_auto.workflows.common import not_implemented
from limbus_auto.workflows.entry import EntryWorkflow
from limbus_auto.workflows.gift_get import GiftGetWorkflow
from limbus_auto.workflows.init_gift import InitGiftWorkflow
from limbus_auto.workflows.theme_pack import ThemePackWorkflow

TRANSIENT = frozenset({"loading", "unknown"})


class MirrorWorkflow:
    def __init__(self, settings: Settings | None = None, until: str = "first_battle") -> None:
        self._settings = settings or Settings()
        self._until = until
        self.entry = EntryWorkflow(self._settings.team_slot)
        self.init_gift = InitGiftWorkflow(self._settings)
        self.gift_get = GiftGetWorkflow()
        self.theme_pack = ThemePackWorkflow(self._settings)
        self.battle = BattleWorkflow()

    def on_resume(self) -> None:
        for w in (self.entry, self.init_gift, self.battle):
            w.on_resume()

    def step(self, view: View):
        scene = view.scene
        if scene in TRANSIENT:
            return Wait(f"transient:{scene}")
        if scene in BATTLE_SCENES:
            step = self.battle.step(view)
            if isinstance(step, Finished):
                return Finished(f"{self._until}_done")
            return step
        if self.battle.in_progress:  # 戰鬥演出後離開了戰鬥場景 = 這場戰鬥結束
            return Finished(f"{self._until}_done")
        if scene in EntryWorkflow.SCENES:
            return self.entry.step(view)
        if scene == "theme_pack":
            return self.theme_pack.step(view)
        if scene == "gift_get":
            return self.gift_get.step(view)
        if scene == "init_gift":
            return self.init_gift.step(view)
        return not_implemented(scene)
