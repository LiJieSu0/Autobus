"""進場：lobby →（Drive）→ 鏡牢選單 → 普通鏡牢 →（有進行中則「繼續」）→ 夢星 → 選隊 → 確認。
每一步的後置條件都是場景轉換（或同場景內出現下一步的錨點）。"""
from __future__ import annotations

from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Expect, Stop, Wait
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import (
    click_anchor,
    click_point,
    left_scene,
    not_implemented,
    stay_scene,
)

# 推測值（尚未實機確認）：選隊頁隊伍列表第 n 格的點擊位置（base 1920x1080）。
TEAM_SLOT_FIRST = (210.0, 300.0)
TEAM_SLOT_STEP = (0.0, 130.0)
TEAM_SLOT_MAX = 8


def team_slot_point(slot: int) -> tuple[float, float]:
    n = slot - 1
    return TEAM_SLOT_FIRST[0] + TEAM_SLOT_STEP[0] * n, TEAM_SLOT_FIRST[1] + TEAM_SLOT_STEP[1] * n


class EntryWorkflow:
    SCENES = frozenset({"lobby", "md_entry", "starlight", "team_select", "mirror_menu", "popup", "title"})

    def __init__(self, team_slot: int = 2) -> None:
        self._team_slot = team_slot
        self._slot_clicked = False

    def on_resume(self) -> None:
        self._slot_clicked = False

    def step(self, view: View):
        handler = getattr(self, f"_{view.scene}", None)
        if handler is None:
            return not_implemented(view.scene)
        return handler(view)

    # ---- 各場景 ----
    def _lobby(self, view: View):
        act = click_anchor(view, "lobby.drive", "lobby:drive", left_scene("lobby", description="lobby->drive"))
        return act or Wait("lobby_drive_not_found")

    def _md_entry(self, view: View):
        # 由進度最深的錨點開始：繼續 > 進入確認 > Enter > 鏡牢分頁
        if view.has("md_entry.resume"):
            return click_anchor(view, "md_entry.resume", "md_entry:resume_running_mirror",
                                left_scene("md_entry", description="resume->in_mirror"))
        if view.has("md_entry.enter_mirror"):
            return click_anchor(view, "md_entry.enter_mirror", "md_entry:enter_mirror_confirm",
                                left_scene("md_entry", description="enter_mirror->next"))
        if view.has("md_entry.enter"):
            return click_anchor(
                view, "md_entry.enter", "md_entry:enter",
                Expect(check=lambda v: v.scene != "md_entry" or v.has("md_entry.enter_mirror"),
                       timeout=8.0, description="enter->confirm_or_next"),
            )
        return click_anchor(
            view, "md_entry.mirror_dungeons", "md_entry:mirror_dungeons",
            Expect(check=lambda v: v.scene != "md_entry" or v.has("md_entry.enter") or v.has("md_entry.resume"),
                   timeout=8.0, description="mirror_dungeons->panel"),
        )

    def _starlight(self, view: View):
        for anchor in ("starlight.confirm", "starlight.enter"):
            act = click_anchor(view, anchor, f"starlight:{anchor}",
                               left_scene("starlight", description="starlight->next"))
            if act:
                return act
        return Wait("starlight_no_button")

    def _team_select(self, view: View):
        if not view.has("team.select_confirm"):
            # 戰鬥前編隊頁（To Battle!）：沿用上次編隊直接出戰（實機：預設已選滿 6/12）
            act = click_anchor(view, "team.to_battle", "team_select:to_battle",
                               left_scene("team_select", timeout=10.0, description="to_battle->battle"))
            return act or not_implemented("team_formation")
        if not 1 <= self._team_slot <= TEAM_SLOT_MAX:
            return Stop(TerminationReason.UNKNOWN, f"team_slot_out_of_range:{self._team_slot}")
        if not self._slot_clicked:
            self._slot_clicked = True
            return click_point(team_slot_point(self._team_slot), f"team_select:slot_{self._team_slot}",
                               stay_scene("team_select", description="slot_clicked"))
        return click_anchor(view, "team.select_confirm", "team_select:confirm",
                            left_scene("team_select", description="team_confirm->next"))

    def _mirror_menu(self, view: View):
        # 實機：「Will you enter Mirror of Sisyphe?」確認框同時命中 mirror_menu.confirm 與 md_entry.enter_mirror，
        # 以後者（有證據是進場確認）為準；其他情況的 mirror_menu（鏡牢內選單）不處理。
        act = click_anchor(view, "md_entry.enter_mirror", "mirror_menu:enter_mirror_confirm",
                           left_scene("mirror_menu", "md_entry", description="enter_mirror->next"))
        return act or not_implemented("mirror_menu")

    def _popup(self, view: View):
        return Stop(TerminationReason.UNKNOWN, "unhandled_popup")

    def _title(self, view: View):
        return not_implemented("title")
