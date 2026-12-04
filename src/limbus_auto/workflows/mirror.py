"""普通鏡牢頂層生命週期（M4a）：entry → init_gift →（未實作場景 Stop）→ battle。
until="first_battle"：第一場戰鬥結束即完成。"""
from __future__ import annotations

from limbus_auto.config.schema import Settings
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Expect, Finished, Stop, Wait
from limbus_auto.perception.view import View
from limbus_auto.workflows.battle import BATTLE_SCENES, BattleWorkflow
from limbus_auto.runtime.controller import is_defeat
from limbus_auto.workflows.common import click_anchor, click_point, not_implemented
from limbus_auto.workflows.defeat import DefeatWorkflow, is_defeat_result
from limbus_auto.workflows.entry import EntryWorkflow
from limbus_auto.workflows.event import EventWorkflow
from limbus_auto.workflows.gift_get import GiftGetWorkflow
from limbus_auto.workflows.map import MapWorkflow
from limbus_auto.workflows.reward_card import RewardCardWorkflow
from limbus_auto.workflows.init_gift import InitGiftWorkflow
from limbus_auto.workflows.settlement import SettlementWorkflow
from limbus_auto.workflows.shop import ShopWorkflow
from limbus_auto.workflows.theme_pack import ThemePackWorkflow

TRANSIENT = frozenset({"loading", "unknown"})
SERVER_ERROR_ANCHORS = ("popup.retry_countdown", "popup.retry", "popup.try_again")
SERVER_RETRY_POINT = (1106.0, 700.0)  # live popup_server_error_01（base 1920x1080）
MAX_SERVER_RETRIES = 3  # 連續按 Retry 仍出錯就停（progress 的 repeated_action 上限也是 3）


class MirrorWorkflow:
    def __init__(self, settings: Settings | None = None, until: str = "first_battle") -> None:
        self._settings = settings or Settings()
        self._until = until
        self.entry = EntryWorkflow(self._settings.team_slot, self._settings.starlight_picks)
        self.init_gift = InitGiftWorkflow(self._settings)
        self.gift_get = GiftGetWorkflow(self._settings)
        self.theme_pack = ThemePackWorkflow(self._settings)
        self.map = MapWorkflow(self._settings)
        self.reward_card = RewardCardWorkflow(self._settings)
        self.battle = BattleWorkflow()
        self.shop = ShopWorkflow(self._settings)
        self.event = EventWorkflow(self._settings)
        self.settlement = SettlementWorkflow()
        self.defeat = DefeatWorkflow()
        # 戰敗自動結算只在整輪（run_end）模式啟用；其他模式維持控制器的立即停止（使用者 2026-12-04）
        self.handles_defeat = self._settings.defeat_auto_settle and until == "run_end"
        self._maps_seen = 0
        self._battles_done = 0
        self._server_retries = 0

    def on_resume(self) -> None:
        for w in (self.entry, self.init_gift, self.gift_get, self.theme_pack, self.map, self.battle,
                  self.reward_card, self.shop, self.event, self.settlement, self.defeat):
            w.on_resume()

    def step(self, view: View):
        scene = view.scene
        if view.has("popup.use_lunacy"):
            # 付費貨幣（Lunacy）彈窗：不論主要場景判成什麼都最優先停下，不點任何東西（Codex 審查 #4）
            return Stop(TerminationReason.RESOURCE_SHORT, f"use_lunacy_popup:scene={scene}")
        if any(view.has(a) for a in SERVER_ERROR_ANCHORS):
            return self._server_error(view)
        self._server_retries = 0
        if self.handles_defeat and (is_defeat(view) or is_defeat_result(view)):
            self.settlement.defeated = True
            return self.defeat.step(view)
        if scene in TRANSIENT:
            return Wait(f"transient:{scene}")
        if scene in ("mirror_menu", "popup") and self.settlement.claim_started and view.has("settle.claim_rewards")                 and not view.has("shop.leave"):
            return self.settlement.confirm_claim(view)  # "Claim the rewards?"
        if scene == "settlement" or (scene == "battle_result" and view.has("settle.battle_statistics")):
            return self.settlement.step(view)
        if self._until == "run_end" and self.settlement.claimed and scene in ("lobby", "md_entry", "title", "starlight"):
            # 看過領取成功證據、且回到大廳／鏡牢選單
            return Finished("run_end_defeat" if self.defeat.active or self.settlement.defeated else "run_end_done")
        if self.handles_defeat and self.defeat.active and not self.defeat.committed and scene in (
                "battle_select", "battle_active"):
            self.defeat.retract()  # 誤判戰敗（live 12/04 r3 戰鬥特效）：還沒按過戰敗按鈕又回到戰鬥 → 照常打
            self.settlement.defeated = False
        if self.handles_defeat and self.defeat.active:
            return self.defeat.step(view)  # 戰敗後、結算尚未開始：Accept results → Confirm
        if scene in BATTLE_SCENES:
            step = self.battle.step(view)
            if isinstance(step, Finished):
                if self._until == "first_battle":
                    return Finished("first_battle_done")
                return not_implemented("battle_result")  # floor_end：戰鬥結算畫面待實機確認
            return step
        if self.battle.in_progress:  # 戰鬥演出後離開了戰鬥場景 = 這場戰鬥結束
            if self._until == "first_battle":
                return Finished("first_battle_done")
            self._battles_done += 1
            self.battle.started = False
            self.battle.on_resume()
        if scene in ("reward_card", "shop") and view.has("gift.get_confirm") and not view.has("shop.purchase"):
            return self.gift_get.step(view)  # 獲得飾品確認框蓋在獎勵卡／商店上，場景分數可能偏向底層頁面
        if scene == "map":
            self._maps_seen += 1
            self.shop.reset()
            self.event.reset()
        if scene in ("mirror_menu", "popup") and view.has("shop.leave") and not (
                view.has("mirror_menu.forfeit") or view.has("mirror_menu.to_window")):
            return self.shop.confirm_leave(view)  # "Leave the shop?" 確認框
        if scene == "event":
            return self.event.step(view)
        if scene in ("shop", "rest"):
            return self.shop.step(view)
        if scene == "theme_pack" and self._until == "floor_end" and self._maps_seen > 0:
            return Finished("floor_end_done")
        if scene in EntryWorkflow.SCENES:
            return self.entry.step(view)
        if scene != "reward_card":
            self.reward_card.on_resume()
        if scene == "reward_card":
            return self.reward_card.step(view)
        if scene == "map":
            return self.map.step(view)
        if scene == "theme_pack":
            return self.theme_pack.step(view)
        if scene == "gift_get":
            return self.gift_get.step(view)
        if scene == "init_gift":
            return self.init_gift.step(view)
        return not_implemented(scene)

    def _server_error(self, view: View):
        """「A server error has occurred」彈窗（live 12/04 商店購買時）：等 Retry 倒數結束再按 Retry。"""
        if view.has("popup.retry_countdown"):
            return Wait("server_error_countdown", 1.0)
        if self._server_retries >= MAX_SERVER_RETRIES:
            return Stop(TerminationReason.UNKNOWN, f"server_error_persists:retries={self._server_retries}")
        self._server_retries += 1
        expect = Expect(check=lambda v: not any(v.has(a) for a in SERVER_ERROR_ANCHORS), timeout=8.0,
                        description="server_error_cleared")
        reason = f"server_error:retry {self._server_retries}/{MAX_SERVER_RETRIES}"
        # popup.try_again 是訊息文字區；按鈕用 popup.retry，認不到就點 Retry 的固定位置（右邊，左邊是 Close）
        return click_anchor(view, "popup.retry", reason, expect) or click_point(SERVER_RETRY_POINT, reason, expect)
