"""普通鏡牢結算（live 2026-12-02 實機流程，英文版）：

1. Victory（戰鬥統計＋右下 Confirm＝battle.finish_confirm）→ 點 Confirm
2. Exploration Complete（settle.complete_100 或 settle.exploration_complete 標題＋右下 Claim Rewards＝settle.claim_rewards）
   → 點 Claim Rewards（戰敗時完成度不到 100%，如 95%）
3. Exploration Reward 對話框（Give Up Rewards／To Window／Claim ✓ -5 腦啡肽）→ **一律點消耗資源的 Claim**
   （settle.use_enkephalin；絕不點 Give Up Rewards＝settle.claim_forfeit、To Window）
4. "Claim the rewards?" 確認框（mirror_menu.confirm，背後仍看得到 settle.claim_rewards）→ Confirm
5. Pass Level Up 彈窗（settle.rewards_acquired ✓）→ Confirm。**看到這個才算領取成功**；之後回大廳。

資源不足：看到 popup.use_lunacy（用付費貨幣補腦啡肽）→ 立即 Stop(RESOURCE_SHORT)，不點任何東西。
戰敗（使用者 2026-12-04）：先由 DefeatWorkflow 處理 dead 畫面與 Accept results，之後同樣走本流程結算；
戰敗結算頁的完成度不是 100%，所以 defeated=True 時 Claim Rewards 不要求 settle.complete_100
（仍絕不點 Give Up Rewards／To Window；Lunacy 彈窗照常停止）。"""
from __future__ import annotations

from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Expect, Stop, Wait
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, click_point, left_scene

MAX_WAITS = 15
SETTLE_SCENES = frozenset({"settlement", "battle_result"})


class SettlementWorkflow:
    def __init__(self) -> None:
        self.notes: list[str] = []
        self.claimed = False  # 已看到領取成功證據（Pass Level Up 彈窗被確認）
        self.defeated = False  # 這輪是戰敗結算：Claim Rewards 不要求 complete_100
        self.claim_started = False  # 已點過 Claim（之後的確認框才歸結算處理）
        self.on_resume()

    def on_resume(self) -> None:
        self._waits = 0
        self._confirm_pt: tuple[float, float] | None = None

    def step(self, view: View):
        if view.has("popup.use_lunacy"):
            self.notes.append("settlement: enkephalin short (use_lunacy popup) -> stop, nothing clicked")
            return Stop(TerminationReason.RESOURCE_SHORT, "enkephalin_short:use_lunacy_popup")
        # 由最深的步驟往回判斷（上層對話框蓋在底層頁面上，底層錨點仍可見）
        if view.has("settle.rewards_acquired"):
            self.claimed = True
            self.notes.append("settlement: claim success evidence (Pass Level Up popup)")
            return click_anchor(view, "settle.rewards_acquired", "settlement:pass_level_up_confirm",
                                Expect(check=lambda v: not v.has("settle.rewards_acquired"), timeout=8.0,
                                       description="pass_level_up->next"))
        if view.has("settle.use_enkephalin") and view.has("settle.claim_forfeit"):
            self.claim_started = True
            return click_anchor(view, "settle.use_enkephalin", "settlement:claim_with_enkephalin (consume resource)",
                                Expect(check=lambda v: not (v.has("settle.use_enkephalin") and v.has("settle.claim_forfeit")),
                                       timeout=6.0, description="claim->confirm_dialog"), retryable=False)
        if view.has("settle.exploration_complete") and not view.has("settle.complete_100"):
            self.defeated = True  # 未達 100%（live 2026-12-04 戰敗結算 95%）：中途接手時也記成戰敗結算
        if view.has("settle.claim_rewards") and (view.has("settle.complete_100") or self.defeated):
            return click_anchor(view, "settle.claim_rewards", "settlement:claim_rewards",
                                Expect(check=lambda v: v.has("settle.use_enkephalin") or v.scene != "settlement", timeout=6.0,
                                       description="claim_rewards->reward_dialog"))
        if view.has("settle.battle_statistics") and view.has("battle.finish_confirm"):
            return click_anchor(view, "battle.finish_confirm", "settlement:victory_confirm",
                                left_scene("battle_result", description="victory_confirm->next"))
        self._waits += 1  # 轉場／動畫中：等
        if self._waits > MAX_WAITS:
            return Stop(TerminationReason.UNKNOWN, f"settlement_unrecognised_page:{view.scene}")
        return Wait("settlement_settling", 0.8)

    def confirm_claim(self, view: View):
        """"Claim the rewards?" 確認框（位置穩定才點：確認框會滑入）。"""
        if view.has("popup.use_lunacy"):
            return Stop(TerminationReason.RESOURCE_SHORT, "enkephalin_short:use_lunacy_popup")
        pt = view.anchor_center("mirror_menu.confirm")
        if pt is None:
            self._waits += 1
            if self._waits > MAX_WAITS:
                return Stop(TerminationReason.UNKNOWN, "settlement_confirm_not_found")
            return Wait("settlement_confirm_appearing", 0.5)
        prev, self._confirm_pt = self._confirm_pt, pt
        if prev is None or abs(prev[0] - pt[0]) > 3 or abs(prev[1] - pt[1]) > 3:
            return Wait("settlement_confirm_sliding", 0.5)
        return click_point(pt, "settlement:claim_confirm",
                           left_scene("mirror_menu", "popup", timeout=10.0, description="claim_confirm->next"))
