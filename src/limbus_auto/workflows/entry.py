"""進場：lobby →（Drive）→ 鏡牢選單 → 普通鏡牢 →（有進行中則「繼續」）→ 夢星 → 選隊 → 確認。
每一步的後置條件都是場景轉換（或同場景內出現下一步的錨點）。"""
from __future__ import annotations

import cv2
import numpy as np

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

# 選隊頁隊伍列表第 n 格的點擊位置（base 1920x1080）。
TEAM_SLOT_FIRST = (190.0, 466.0)  # live 2026-12-02 team_select_01：左側清單 TEAMS #1 的中心（舊值 (210,300) 是推測，點到標頭 → 永遠是 TEAM #1）
TEAM_SLOT_STEP = (0.0, 54.0)
TEAM_SLOT_MAX = 7  # 清單一次可見 7 格
TEAM_SLOT_HALF = (78, 24)  # 格子半寬／半高（含橘色選取框）
TEAM_SLOT_MIN_ORANGE = 0.05  # live：選中格橘框佔 0.11，其餘 0
TEAM_SLOT_MAX_CLICKS = 2


def team_slot_point(slot: int) -> tuple[float, float]:
    n = slot - 1
    return TEAM_SLOT_FIRST[0] + TEAM_SLOT_STEP[0] * n, TEAM_SLOT_FIRST[1] + TEAM_SLOT_STEP[1] * n


def team_slot_orange(base: np.ndarray, slot: int) -> float:
    """第 slot 格內橘色選取框的像素比例（base BGR 影像）。"""
    cx, cy = (int(round(v)) for v in team_slot_point(slot))
    hw, hh = TEAM_SLOT_HALF
    roi = base[max(cy - hh, 0):cy + hh, max(cx - hw, 0):cx + hw]
    if roi.size == 0:
        return 0.0
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return float(((h >= 5) & (h <= 25) & (s > 150) & (v > 180)).mean())


# 星光（Grace of the Sisyphean Star）卡片：2 排 × 5 張，點卡片說明區（live starlight_01，base）
STARLIGHT_CARD_X = (344.0, 643.0, 939.0, 1236.0, 1533.0)
STARLIGHT_CARD_Y = (400.0, 760.0)


def starlight_card_point(n: int) -> tuple[float, float]:
    """第 n 張（1~5 上排、6~10 下排，由左而右）的點擊位置。"""
    row, col = divmod(n - 1, 5)
    return STARLIGHT_CARD_X[col], STARLIGHT_CARD_Y[row]


def selected_team_slot(base: np.ndarray) -> int | None:
    """目前被選中（橘框）的隊伍格；沒有明確的選取框時回 None。"""
    scores = {n: team_slot_orange(base, n) for n in range(1, TEAM_SLOT_MAX + 1)}
    best = max(scores, key=scores.get)
    return best if scores[best] >= TEAM_SLOT_MIN_ORANGE else None


class EntryWorkflow:
    SCENES = frozenset({"lobby", "md_entry", "starlight", "team_select", "mirror_menu", "popup", "title"})

    def __init__(self, team_slot: int = 2, starlight_picks: list[int] | None = None) -> None:
        self._team_slot = team_slot
        self._slot_clicks = 0
        self._starlight_todo = list(starlight_picks or [])

    def on_resume(self) -> None:
        self._slot_clicks = 0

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
        # 使用者 2026-12-02：星光選上排由左數 4 張（設定 starlight_picks），選完才 Enter
        if self._starlight_todo and view.has("starlight.enter") and not view.has("starlight.confirm"):
            n = self._starlight_todo.pop(0)
            return click_point(starlight_card_point(n), f"starlight:pick_{n}",
                               stay_scene("starlight", description="starlight_card_clicked"))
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
        # 實機 2026-12-02：點錯位置時遊戲維持 TEAMS #1 且照樣能 Confirm → 必須看到橘框落在目標格才確認
        selected = selected_team_slot(view.ctx.base)
        if selected != self._team_slot:
            if self._slot_clicks >= TEAM_SLOT_MAX_CLICKS:
                return Stop(TerminationReason.UNKNOWN,
                            f"team_slot_not_selected:want={self._team_slot},selected={selected}")
            self._slot_clicks += 1
            return click_point(team_slot_point(self._team_slot), f"team_select:slot_{self._team_slot}",
                               stay_scene("team_select", description="slot_clicked"))
        return click_anchor(view, "team.select_confirm", f"team_select:confirm (slot {selected} selected)",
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
