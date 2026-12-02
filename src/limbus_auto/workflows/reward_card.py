"""戰後獎勵卡（Select Encounter Reward Card）：選一張卡 → Confirm。
版面為固定的對話框（live 2026-12-02，1920 基準）：卡片中心 y=430，第 n 張 x=830+310*(n-1)；Confirm (1208,793)。
目前沒有卡面辨識：固定選第一張（左起）；決策理由進 trace（reason 含 fallback）。Cancel 絕不點。"""
from __future__ import annotations

from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Stop
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_point, left_scene, stay_scene

CARD_FIRST_X = 830.0
CARD_STEP_X = 310.0
CARD_Y = 430.0
CONFIRM = (1208.0, 793.0)
MAX_CONFIRM_ATTEMPTS = 3


class RewardCardWorkflow:
    def __init__(self) -> None:
        self.on_resume()

    def on_resume(self) -> None:
        self._card_clicked = False
        self._confirms = 0

    def step(self, view: View):
        if view.scene != "reward_card":
            return Stop(TerminationReason.UNKNOWN, f"reward_card_unexpected_scene:{view.scene}")
        if not self._card_clicked:
            self._card_clicked = True
            return click_point((CARD_FIRST_X, CARD_Y), "reward_card:pick_card_1 (fallback:leftmost)",
                               stay_scene("reward_card", timeout=2.0, description="card_clicked"),
                               retryable=False)
        if self._confirms >= MAX_CONFIRM_ATTEMPTS:
            return Stop(TerminationReason.UNKNOWN, "reward_card_confirm_not_accepted")
        self._confirms += 1
        return click_point(CONFIRM, "reward_card:confirm",
                           left_scene("reward_card", timeout=8.0, description="reward_confirm->next"))
