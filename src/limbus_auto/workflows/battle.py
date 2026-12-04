"""戰鬥：技能選擇畫面 → P → 驗證勝率已選中 → Enter → 驗證進入演出 → 等下一個選擇／戰鬥結束。
戰敗由控制器攔截：預設立即停止（不送輸入）；run_end 模式交給 DefeatWorkflow 走 Accept results → 結算。
這裡不會對戰敗畫面做任何事。"""
from __future__ import annotations

from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Act, Expect, Finished, Stop, Wait
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_point

BATTLE_SCENES = frozenset({"battle_select", "battle_active", "battle_result"})
MAX_KEY_ATTEMPTS = 2
MAX_ENTER_CYCLES = 3  # P→Enter 循環上限
# 卡住時的滑鼠「喚醒」點擊：左下角空白暗區（live run 6 戰鬥畫面，不是角色、技能或按鈕）
NUDGE_POINT = (170.0, 840.0)
NUDGE_CLICKS = 2
# 勝率模式「已選中」的 UI 證據：技能卡條（battle.win_rate_card），或齒輪上方的 START 牌子（技能都選好才出現；
# live 12/04 7 人隊伍卡條認不到，又按一次 P 反而取消選擇——P 是開關）。
WIN_RATE_EVIDENCE = ("battle.win_rate_card", "battle.start_plate")


def win_rate_selected(view: View) -> bool:
    return view.scene == "battle_select" and any(view.has(a) for a in WIN_RATE_EVIDENCE)


class BattleWorkflow:
    def __init__(self) -> None:
        self.started = False  # 看過戰鬥演出
        self.on_resume()

    def on_resume(self) -> None:
        self._p_sent = False
        self._p_attempts = 0
        self._enter_attempts = 0
        self._nudges_due = 0
        self._p_nudged = False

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
        if self._nudges_due > 0:
            # 實機 run 6/7：劇情字幕後鍵盤完全沒反應（P 也選不上技能）；使用者：先用滑鼠點幾下再回鍵盤
            self._nudges_due -= 1
            return click_point(NUDGE_POINT, f"battle:mouse_nudge (cycle {self._enter_attempts})",
                               Expect(check=lambda v: True, timeout=1.0, description="mouse_nudge"),
                               retryable=False)
        if self._p_sent and win_rate_selected(view):
            self._enter_attempts += 1
            # Enter 若沒開打（下一步仍在選技能畫面）：先滑鼠點幾下 → 重按 P → Enter（使用者 2026-12-02）
            self._p_sent = False
            self._p_attempts = 0
            self._nudges_due = NUDGE_CLICKS
            return Act(
                ActionKind.KEY, "battle:enter", key="enter", retryable=True,
                expect=Expect(scenes=frozenset({"battle_active", "battle_result"}), timeout=10.0,
                              description="enter->battle_active"),
            )
        if self._p_attempts >= MAX_KEY_ATTEMPTS:
            if self._p_nudged:
                return Stop(TerminationReason.UNKNOWN, "win_rate_not_selected")
            self._p_nudged = True  # P 沒反應：同樣先滑鼠點幾下，再給 P 一輪機會
            self._p_attempts = 0
            self._nudges_due = NUDGE_CLICKS - 1
            return click_point(NUDGE_POINT, "battle:mouse_nudge (p)",
                               Expect(check=lambda v: True, timeout=1.0, description="mouse_nudge"),
                               retryable=False)
        self._p_attempts += 1
        self._p_sent = True
        return Act(
            ActionKind.KEY, "battle:p_win_rate", key="p", retryable=True,
            expect=Expect(check=win_rate_selected, timeout=3.0, description="p->win_rate_selected"),
        )
