"""EGO 飾品相關畫面（gift_get 場景）：
- 三選一／多選（Acquire E.G.O Gift 卡片＋ "Select n/m"）：OCR 卡名 → catalog 關鍵字 → 依權重選（pick_by_names），
  點卡、以 OCR 讀 Select 計數確認選中、再點 Select。絕不點 Refuse Gift。
- 「E.G.O Gift GET!」確認框：只點 Confirm（gift.get_confirm）。"""
from __future__ import annotations

import re

import cv2
import numpy as np

from limbus_auto.config.schema import Settings
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Expect, Stop, Wait
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, click_point, not_implemented
from limbus_auto.workflows.gift_pick import pick_by_names

TITLE_ROI = (360, 255, 1230, 60)  # 三張卡的標題列（live 2026-12-02，1920 基準）
COUNT_ROI = (1580, 830, 260, 80)  # "Select 0/1"
CARD_BODY_Y = 420.0
OWNED_ROI = (360, 205, 1300, 75)  # 卡片上緣一帶：已擁有的飾品左上角有「Owned」字樣（使用者 2026-12-02）
CARD_HALF_W = 190  # 卡寬約 375（base）
MAX_TITLE_WAITS = 10
MAX_CARD_ATTEMPTS = 3
SELECT_ON_MIN = 130


def parse_count(text: str) -> tuple[int, int]:
    m = re.search(r"(\d+)\s*/\s*(\d+)", text)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 1)


def parse_count_opt(text: str) -> tuple[int, int] | None:
    """畫面上沒有 n/m 字樣（單張卡的版面）時回 None。"""
    return parse_count(text) if re.search(r"\d+\s*/\s*\d+", text) else None


def owned_cards(view: View, centers: list[float]) -> frozenset[int]:
    """左上角有「Owned」的卡（索引）：Owned 字樣中心落在該卡左半部。"""
    xs = [l.box[0] + l.box[2] / 2 for l in view.ocr(OWNED_ROI, 0.3) if "owned" in l.text.lower()]
    return frozenset(i for i, cx in enumerate(centers) if any(cx - CARD_HALF_W <= x < cx for x in xs))


def select_enabled(view: View) -> bool:
    """Select 鈕是否已啟用：停用時文字是暗灰（亮度 95 百分位約 56），啟用時亮白（約 206）。"""
    box = view.anchor_box("gift.acquire_select")
    if box is None:
        return False
    x, y, w, h = box
    g = cv2.cvtColor(view.frame.base, cv2.COLOR_BGR2GRAY)[y:y + h, x:x + w]
    return g.size > 0 and float(np.percentile(g, 95)) > SELECT_ON_MIN


class GiftGetWorkflow:
    def __init__(self, settings: Settings | None = None) -> None:
        self._weights = (settings or Settings()).keyword_weights
        self.notes: list[str] = []
        self.on_resume()

    def on_resume(self) -> None:
        self._cards: list[tuple[str, float]] | None = None  # (卡名, 中心 x)
        self._order: list[int] = []
        self._clicked: list[int] = []
        self._attempts: dict[int, int] = {}
        self._seen_titles: list[str] | None = None
        self._title_waits = 0

    def step(self, view: View):
        if view.has("gift.acquire_select") and not view.has("gift.get_confirm"):  # GET 確認框會蓋在三選一上
            return self._pick(view)
        self.on_resume()
        act = click_anchor(view, "gift.get_confirm", "gift_get:confirm",
                           Expect(check=lambda v: v.scene not in ("gift_get", "init_gift") and not v.has("gift.get_confirm")
                                  and not v.has("gift.acquire_select"),
                                  timeout=8.0, description="gift_get_confirm->next"))
        return act or not_implemented("gift_get")

    @staticmethod
    def _count_text(view: View) -> str:
        return " ".join(l.text for l in view.ocr(COUNT_ROI, 0.3))

    def _pick(self, view: View):
        if self._cards is None:
            lines = sorted(view.ocr(TITLE_ROI, 0.3), key=lambda l: l.box[0])
            titles = [l.text for l in lines]
            if not lines or titles != self._seen_titles:  # 卡片滑入動畫中：連續兩次讀到相同標題才決定
                self._seen_titles = titles or None
                self._title_waits += 1
                if self._title_waits > MAX_TITLE_WAITS:
                    return Stop(TerminationReason.UNKNOWN, "gift_pick_titles_unreadable")
                return Wait("gift_pick_titles_settling", 0.8)
            # 長卡名會折成兩行（live run 15："Economy Class Discount" / "Voucher"）：x 中心相近的行併成同一張卡
            from limbus_auto.workflows.theme_pack import group_titles
            self._cards = group_titles(lines)
            n = parse_count(self._count_text(view))[1]
            owned = owned_cards(view, [c[1] for c in self._cards])
            choices = pick_by_names([c[0] for c in self._cards], self._weights, n, owned)
            if not choices:  # 計數讀成 0/0 等
                return Stop(TerminationReason.UNKNOWN, f"gift_pick_no_choice:{self._count_text(view)}")
            self._order = [c.index for c in choices]
            self.notes.append("gift_pick: " + choices[0].reason + f" -> {[self._cards[i][0] for i in self._order]}")
        cnt = parse_count_opt(self._count_text(view))
        cur, need = cnt if cnt else (len(self._clicked), 1)
        ready = select_enabled(view) and (cnt is None or cur >= need) and (self._clicked or len(self._cards) == 1)
        if ready:
            act = click_anchor(view, "gift.acquire_select", f"gift_pick:select ({cur}/{need} enabled)",
                               Expect(check=lambda v: v.has("gift.get_confirm") or v.scene != "gift_get", timeout=6.0,
                                      description="select->get_popup"), retryable=False)
            return act or Stop(TerminationReason.UNKNOWN, "gift_pick_select_not_found")
        # 下一張要點的卡：已選 cur 張 → 依序取第 cur+1 名；同一張最多重點 MAX_CARD_ATTEMPTS 次
        # （卡片滑入動畫中第一下可能沒吃到；計數顯示還沒選中時再點是安全的，不會取消選取）
        i = self._order[min(cur, len(self._order) - 1)]
        if self._attempts.get(i, 0) >= MAX_CARD_ATTEMPTS:
            return Stop(TerminationReason.UNKNOWN, f"gift_pick_count_stuck:{cur}/{need}")
        self._attempts[i] = self._attempts.get(i, 0) + 1
        self._clicked.append(i)
        name, cx = self._cards[i]
        return click_point((cx, CARD_BODY_Y), f"gift_pick:card {name}",
                           Expect(check=lambda v: v.scene == "gift_get", timeout=1.5, description="card_clicked"),
                           retryable=False)
