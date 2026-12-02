"""戰鬥：技能選擇畫面 → P → 驗證勝率已選中 → Enter → 驗證進入演出 → 等下一個選擇／戰鬥結束。
戰敗由控制器在任何畫面立即處理（不送任何輸入），這裡不會對戰敗畫面做任何事。"""
from __future__ import annotations

from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Act, Expect, Finished, Stop, Wait
from limbus_auto.perception.view import View

BATTLE_SCENES = frozenset({"battle_select", "battle_active", "battle_result"})
MAX_KEY_ATTEMPTS = 2
MAX_ENTER_CYCLES = 3  # P→Enter 循環上限
# 勝率模式「已選中」的 UI 證據：技能卡條（battle.win_rate_card）。實機尚未確認 P 之前是否已可見。
WIN_RATE_EVIDENCE = "battle.win_rate_card"


def win_rate_selected(view: View) -> bool:
    return view.scene == "battle_select" and view.has(WIN_RATE_EVIDENCE)


class BattleWorkflow:
    def __init__(self) -> None:
        self.started = False  # 看過戰鬥演出
        self.on_resume()

    def on_resume(self) -> None:
        self._p_sent = False
        self._p_attempts = 0
        self._enter_attempts = 0

    @property
    def in_progress(self) -> bool:
        return self.started

    def step(self, view: View):
        scene = view.scene
        if scene == "battle_result":
            return Finished("battle_result")
        if scene == "battle_active":
            self.started = True
            self.on_resume()
            return Wait("battle_animation", 1.0)
        if scene != "battle_select":
            return Stop(TerminationReason.UNKNOWN, f"battle_unexpected_scene:{scene}")
        if self._enter_attempts >= MAX_ENTER_CYCLES:
            return Stop(TerminationReason.UNKNOWN, "enter_not_accepted")
        if self._p_sent and win_rate_selected(view):
            self._enter_attempts += 1
            # 實機 run 6：敵人倒下又復活的劇情字幕後，Enter 沒反應；使用者：重按 P 就好。
            # 所以 Enter 若沒開打（仍在選技能畫面），下一步先重按 P 再 Enter。
            self._p_sent = False
            self._p_attempts = 0
            return Act(
                ActionKind.KEY, "battle:enter", key="enter", retryable=True,
                expect=Expect(scenes=frozenset({"battle_active", "battle_result"}), timeout=10.0,
                              description="enter->battle_active"),
            )
        if self._p_attempts >= MAX_KEY_ATTEMPTS:
            return Stop(TerminationReason.UNKNOWN, "win_rate_not_selected")
        self._p_attempts += 1
        self._p_sent = True
        return Act(
            ActionKind.KEY, "battle:p_win_rate", key="p", retryable=True,
            expect=Expect(check=win_rate_selected, timeout=3.0, description="p->win_rate_selected"),
        )
