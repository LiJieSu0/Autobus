"""戰敗（全員死亡）自動結算（使用者 2026-12-04 決定）：不停止，走 Accept results → 結算。

實機 2026-12-04（第 5 層 5/5 戰敗，fixture live/defeat_popup_01.png）：全員死亡後是**一個彈窗**——
左邊 "Floor In Progress 5/5 / All participating Sinners have been killed"，右邊三個選項
"Return to Stage Select" / "Retry Stage" / "Accept results and return to Stage select"，下方 ✓ Confirm
（＝defeat.dead_all_confirm；彈窗上的鍊條＝defeat.dead_all）。沒選選項時按 Confirm 沒反應。

流程（全程防禦式）：
1. OCR 中央區域，找 "accept result"（去空白比對；OCR 常吃掉空白）那行，點它＝選取選項（最多點 MAX_ACCEPT_CLICKS 次）。
2. **選過 Accept results 之後**才按 Confirm（OCR "confirm"、defeat.dead_all_confirm 或 mirror_menu.confirm）；
   沒看到 Accept results 就不按 Confirm，避免確認到 Retry Stage／Return to Stage Select。
   **絕不點任何含 "retry" 的行**，也不碰 Lunacy（mirror 全域已先停）。
3. 任何認不得的畫面連續超過 MAX_WAITS 次（每次點擊成功後重算）→ Stop(DEFEAT, "defeat_unhandled:<scene>")，
   等同原本的停止行為。
4. 彈窗 Confirm 之後是 "Defeat" 結果頁（scene battle_result，沒有 settle.battle_statistics；右下 ✓ Confirm
   ＝battle.finish_confirm，實機 live/defeat_result_01.png）→ 點 Confirm。
之後的結算頁交給 SettlementWorkflow（mirror 轉交）。"""
from __future__ import annotations

from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Expect, Stop, Wait
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, click_point, left_scene

MAX_WAITS = 15  # 每個階段（點擊成功後重算）
MAX_ACCEPT_CLICKS = 2
DEFEAT_OCR_ROI = (300, 150, 1320, 800)  # 彈窗所在的中央區域（base 1920x1080）
OCR_MIN_SCORE = 0.3
CONFIRM_ANCHORS = ("defeat.dead_all_confirm", "mirror_menu.confirm")
DEFEAT_TITLE_ROI = (1350, 150, 520, 200)  # Defeat 結果頁右上的紅字 "Defeat"（實機 base ≈ (1638, 248)）


def _lines(view: View, needle: str) -> list:
    """OCR 行中（去空白、小寫）含 needle 且不含 "retry" 的行。"""
    out = []
    for ln in view.ocr(DEFEAT_OCR_ROI, OCR_MIN_SCORE):
        t = ln.text.lower().replace(" ", "")
        if needle in t and "retry" not in t:
            out.append(ln)
    return out


def _center(ln) -> tuple[float, float]:
    x, y, w, h = ln.box
    return x + w / 2, y + h / 2


def _confirm_point(view: View) -> tuple[float, float] | None:
    for a in CONFIRM_ANCHORS:
        pt = view.anchor_center(a)
        if pt is not None:
            return pt
    confirm = [ln for ln in _lines(view, "confirm") if len(ln.text.replace(" ", "")) <= 10]
    return _center(confirm[0]) if confirm else None


def is_defeat_result(view: View) -> bool:
    """"Defeat" 結果頁：battle_result、右下 Confirm、沒有勝利頁的戰鬥統計，且標題 OCR 讀到 defeat。
    （中途接手時沒看過戰敗彈窗也認得出來。）"""
    if view.scene != "battle_result" or not view.has("battle.finish_confirm") or view.has("settle.battle_statistics"):
        return False
    return any("defeat" in ln.text.lower() for ln in view.ocr(DEFEAT_TITLE_ROI, OCR_MIN_SCORE))


class DefeatWorkflow:
    def __init__(self) -> None:
        self.notes: list[str] = []
        self.active = False  # 已看過戰敗畫面：之後的非結算畫面都歸這裡處理
        self._accept_clicked = False
        self._accept_clicks = 0
        self._popup_confirmed = False  # 戰敗彈窗的 Confirm 已按（之後才處理 Defeat 結果頁）
        self.on_resume()

    def on_resume(self) -> None:
        self._waits = 0

    @property
    def committed(self) -> bool:
        """已在戰敗畫面上按過東西（選 Accept results／Confirm）：之後不能再當成誤判撤回。"""
        return self._accept_clicked or self._popup_confirmed

    def retract(self) -> None:
        """誤判戰敗（還沒按過任何東西、畫面又回到正常戰鬥）：回到未啟動狀態。"""
        self.active = False
        self._accept_clicks = 0
        self._waits = 0
        self.notes.append("defeat: false alarm (back in battle before any click) -> retracted")

    def step(self, view: View):
        from limbus_auto.runtime.controller import is_defeat

        if not self.active:
            self.active = True
            self.notes.append("defeat: detected -> auto settle (Accept results), never Retry")
        if view.scene == "battle_result" and view.has("battle.finish_confirm") and (
                self._popup_confirmed or is_defeat_result(view)):
            self._waits = 0
            self.notes.append("defeat: confirm Defeat result page")
            return click_anchor(view, "battle.finish_confirm", "defeat:result_confirm",
                                left_scene("battle_result", description="defeat_result_confirm->next"))
        confirm_pt = _confirm_point(view)
        if self._accept_clicked and confirm_pt is not None:
            self._waits = 0
            self._popup_confirmed = True
            self.notes.append("defeat: click Confirm")
            return click_point(confirm_pt, "defeat:confirm",
                               Expect(check=lambda v: not is_defeat(v) and not _lines(v, "acceptresult"),
                                      timeout=8.0, description="defeat_confirm->next"))
        accept = _lines(view, "acceptresult")
        if accept and self._accept_clicks < MAX_ACCEPT_CLICKS:
            # 選項：點了文字不會消失，不驗證消失；下一步改按 Confirm
            self._accept_clicked = True
            self._accept_clicks += 1
            self._waits = 0
            self.notes.append("defeat: select 'Accept results'")
            return click_point(_center(accept[0]), "defeat:accept_results",
                               Expect(check=lambda v: True, timeout=1.0, description="accept_results_selected"),
                               retryable=False)
        return self._wait(view)

    def _wait(self, view: View):
        self._waits += 1
        if self._waits > MAX_WAITS:
            return Stop(TerminationReason.DEFEAT, f"defeat_unhandled:{view.scene}")
        return Wait("defeat_settling", 0.8)
