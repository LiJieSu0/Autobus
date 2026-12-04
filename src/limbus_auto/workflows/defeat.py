"""戰敗（全員死亡）自動結算（使用者 2026-12-04 決定）：不停止，走 Accept results → 結算。

沒有實機截圖，所以全程防禦式：
1. defeat 場景：看得到 defeat.dead_all_confirm（✓ 鈕）就點；否則等動畫。
2. 之後的非結算畫面（LALC 研究：Floor In Progress / Retry Stage / Accept results 三選項彈窗）：
   OCR 中央區域，找含 "accept result" 的行就點它（選項）；**選過 Accept results 之後**才按 "confirm"
   （或 mirror_menu.confirm）——沒看到 Accept results 就不按 Confirm，避免確認到預設的 Retry Stage。
   **絕不點任何含 "retry" 的行**（Retry / Retry Stage），也不碰 Lunacy（mirror 全域已先停）。
3. 任何認不得的畫面連續超過 MAX_WAITS 次（每次點擊成功後重算） → Stop(DEFEAT, "defeat_unhandled:<scene>")，等同原本的停止行為。
之後的結算頁交給 SettlementWorkflow（mirror 轉交）。"""
from __future__ import annotations

from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Expect, Stop, Wait
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, click_point

MAX_WAITS = 15  # 每個階段（點擊成功後重算）
MAX_ACCEPT_CLICKS = 2
DEFEAT_OCR_ROI = (300, 150, 1320, 800)  # 彈窗選項所在的中央區域（base 1920x1080）
OCR_MIN_SCORE = 0.3


def _lines(view: View, needle: str) -> list:
    """OCR 行中文字含 needle（小寫比對）且不含 "retry" 的行。"""
    out = []
    for ln in view.ocr(DEFEAT_OCR_ROI, OCR_MIN_SCORE):
        t = ln.text.lower()
        if needle in t and "retry" not in t:
            out.append(ln)
    return out


def _center(ln) -> tuple[float, float]:
    x, y, w, h = ln.box
    return x + w / 2, y + h / 2


class DefeatWorkflow:
    def __init__(self) -> None:
        self.notes: list[str] = []
        self.active = False  # 已看過戰敗畫面：之後的非結算畫面都歸這裡處理
        self._accept_clicked = False
        self._accept_clicks = 0
        self.on_resume()

    def on_resume(self) -> None:
        self._waits = 0

    def step(self, view: View):
        from limbus_auto.runtime.controller import is_defeat

        if not self.active:
            self.active = True
            self.notes.append("defeat: detected -> auto settle (Accept results), never Retry")
        if is_defeat(view):
            if view.has("defeat.dead_all_confirm"):
                self._waits = 0
                return click_anchor(
                    view, "defeat.dead_all_confirm", "defeat:dead_all_confirm",
                    Expect(check=lambda v: not is_defeat(v), timeout=6.0, description="defeat_confirm->next"))
            return self._wait(view)
        confirm = _lines(view, "confirm")
        confirm_pt = _center(confirm[0]) if confirm else view.anchor_center("mirror_menu.confirm")
        if self._accept_clicked and confirm_pt is not None:
            # 一定要先選過 Accept results 才按 Confirm：彈窗預設選項可能是 Retry Stage
            self._waits = 0
            self.notes.append("defeat: click Confirm")
            return click_point(confirm_pt, "defeat:confirm",
                               Expect(check=lambda v: v.scene != view.scene or not _lines(v, "confirm"),
                                      timeout=6.0, description="defeat_confirm_dialog->next"))
        accept = _lines(view, "accept result")
        if accept and self._accept_clicks < MAX_ACCEPT_CLICKS:
            # Accept results 是彈窗裡的選項，點了文字不會消失：不驗證消失，下一步改按 Confirm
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
