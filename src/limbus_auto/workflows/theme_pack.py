"""主題包選擇：OCR 卡名 → catalog 主題 → 白名單 > 專屬飾品關鍵字分數 > 最左，黑名單排除；
把選中的卡片從中心往下拖曳（遊戲提示 "Select a Pack And Pull"）。

卡片數量會隨星光變動（3～5 張、互相重疊），所以點擊 x 取卡名文字的中心。讀不到任何卡名時退回最左卡。
全部都是黑名單（使用者 2026-12-04）：按右上 Refresh（theme_pack.refresh），每輪最多 theme_refresh_max 次
（開場星光給的免費次數）；按了卡名沒變＝次數用完。不能再重整時選黑名單中排最後（最不危險）的那張，不停下。"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from limbus_auto.config.schema import Settings
from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Act, Stop, Wait
from limbus_auto.perception.view import View
from limbus_auto.workflows.common import click_anchor, left_scene
from limbus_auto.workflows.gift_pick import CATALOG, gift_score

CARD_CENTERS = ((640.0, 530.0), (960.0, 530.0), (1275.0, 530.0))
DRAG_DY = 350.0
DRAG_SECONDS = 0.5
CARD_Y = 530.0
TITLE_ROI = (150, 600, 1650, 140)  # 卡名文字帶（live theme_pack_01／run 6，base）
SAME_CARD_DX = 120  # 同一張卡的多行卡名（"Nest, Workshop, and" / "Technology"）x 中心相近
MIN_NAME_RATIO = 0.6


@dataclass(frozen=True)
class PackCard:
    text: str
    theme: dict | None
    x: float


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


@lru_cache(maxsize=1)
def load_themes() -> tuple[dict, ...]:
    return tuple(json.loads((CATALOG / "themes.json").read_text(encoding="utf-8")))


def match_theme(text: str, themes=None) -> dict | None:
    q = norm(text)
    if len(q) < 4:
        return None
    best, best_r = None, MIN_NAME_RATIO
    for t in themes if themes is not None else load_themes():
        r = SequenceMatcher(None, q, norm(t["name"])).ratio()
        if r > best_r:
            best, best_r = t, r
    return best


def group_titles(lines) -> list[tuple[str, float]]:
    """OCR 行 → [(卡名, x 中心)]，由左而右；x 中心相近的行視為同一張卡（由上而下接起來）。"""
    groups: list[list] = []
    for l in sorted(lines, key=lambda l: l.box[0] + l.box[2] / 2):
        cx = l.box[0] + l.box[2] / 2
        if groups and abs(cx - groups[-1][0]) <= SAME_CARD_DX:
            groups[-1][1].append(l)
        else:
            groups.append([cx, [l]])
    out = []
    for cx, ls in groups:
        ls.sort(key=lambda l: l.box[1])
        out.append((" ".join(l.text for l in ls), sum(l.box[0] + l.box[2] / 2 for l in ls) / len(ls)))
    return out


def read_cards(view: View, themes=None) -> list[PackCard]:
    return [PackCard(t, match_theme(t, themes), x) for t, x in group_titles(view.ocr(TITLE_ROI, 0.3))]


def theme_score(theme: dict | None, weights: dict[str, int]) -> int:
    return 0 if theme is None else sum(gift_score(g, weights) for g in theme.get("gift_ids", []))


def choose_card(cards: list[PackCard], s: Settings) -> tuple[PackCard | None, str]:
    """白名單 > 認得的卡 > 專屬飾品關鍵字分數高 > 左；黑名單（catalog 名稱或 OCR 文字）排除。"""
    black = {norm(b) for b in s.theme_blacklist}
    white = {norm(w) for w in s.theme_whitelist}

    def name(c: PackCard) -> str:
        return c.theme["name"] if c.theme else c.text

    allowed = [c for c in cards if norm(name(c)) not in black and norm(c.text) not in black]
    if not allowed:
        return None, "all_blacklisted"
    for c in allowed:
        if norm(name(c)) in white:
            return c, f"whitelist:{name(c)}"
    # 讀不出卡名（對不到 catalog，例如 S.E.A. 花體字卡名）的卡排在認得的卡之後：它可能正是黑名單包（live 12/04）
    best = max(allowed, key=lambda c: (c.theme is not None, theme_score(c.theme, s.keyword_weights), -c.x))
    skipped = [name(c) for c in cards if c not in allowed]
    return best, f"score={theme_score(best.theme, s.keyword_weights)}:{name(best)}" + (f" skipped={skipped}" if skipped else "")


def least_dangerous(cards: list[PackCard], s: Settings) -> PackCard:
    """全是黑名單時：黑名單排越後面越不危險，取排最後的；同名次取左。"""
    order = [norm(b) for b in s.theme_blacklist]

    def rank(c: PackCard) -> int:
        keys = {norm(c.theme["name"]) if c.theme else "", norm(c.text)}
        return max((i for i, b in enumerate(order) if b in keys), default=len(order))

    return max(cards, key=lambda c: (rank(c), -c.x))


def pick_pack(names: list[str] | None, whitelist: list[str], blacklist: list[str]) -> tuple[int | None, str]:
    """回傳 (卡片索引, 理由)；全被黑名單排除回 (None, ...)。"""
    if not names:
        return 0, "no_names_leftmost"
    low_black = {b.lower() for b in blacklist}
    low_white = [w.lower() for w in whitelist]
    allowed = [i for i, n in enumerate(names) if n.lower() not in low_black]
    if not allowed:
        return None, "all_blacklisted"
    for i in allowed:
        if names[i].lower() in low_white:
            return i, f"whitelist:{names[i]}"
    return allowed[0], f"leftmost_allowed:{names[allowed[0]]}"


MAX_NAME_WAITS = 10  # 卡片淡入期間讀不到卡名：最多等這麼多次（每次 0.8 秒）才退回最左卡
REFRESH_SETTLE_WAITS = 5  # 按 Refresh 後卡名仍與按之前相同：再等這麼多次才判定「次數用完」（換卡動畫）


def _still_theme_pack():
    from limbus_auto.domain.steps import Expect

    # 按 Refresh 後應該還在選包畫面；跳出任何彈窗（例如要花費的確認框）就讓控制器停下，不去確認
    return Expect(check=lambda v: v.scene == "theme_pack", timeout=3.0, description="refresh->still_theme_pack")


class ThemePackWorkflow:
    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or Settings()
        self._refreshes = 0  # 本輪已按的 Refresh 次數（不隨 on_resume 歸零）
        self._refresh_exhausted = False
        self.picks: list[str] = []  # 本輪依序選了哪些包（供統計）
        self.on_resume()

    def on_resume(self) -> None:
        self._waits = 0
        self._last_titles: list[str] | None = None
        self._pre_refresh: list[str] | None = None  # 按 Refresh 前的卡名
        self._refresh_waits = 0

    def step(self, view: View):
        if view.scene != "theme_pack":
            return Stop(TerminationReason.UNKNOWN, f"theme_pack_unexpected_scene:{view.scene}")
        cards = read_cards(view)
        titles = [c.text for c in cards]
        if (not cards or titles != self._last_titles) and self._waits < MAX_NAME_WAITS:
            # live run 13：Floor 1 主題包畫面還在淡入（全黑）就決定 → 讀不到卡名退回最左 → 拖到 Automated Factory。
            # 連續兩次讀到相同卡名才決定
            self._waits += 1
            self._last_titles = titles
            return Wait("theme_pack_titles_settling", 0.8)
        if self._pre_refresh is not None and titles == self._pre_refresh:
            if self._refresh_waits < REFRESH_SETTLE_WAITS:
                self._refresh_waits += 1
                return Wait("theme_pack_refresh_settling", 0.8)
            self._refresh_exhausted = True  # 按了 Refresh 卡名沒變：次數用完
        if cards:
            card, why = choose_card(cards, self._s)
            if card is None:
                if (not self._refresh_exhausted and self._refreshes < self._s.theme_refresh_max
                        and view.has("theme_pack.refresh")):
                    self._refreshes += 1
                    pre = titles
                    self.on_resume()
                    self._pre_refresh = pre
                    return click_anchor(view, "theme_pack.refresh",
                                        f"theme_pack:refresh {self._refreshes}/{self._s.theme_refresh_max} (all_blacklisted:{pre})",
                                        _still_theme_pack(), retryable=False)
                card = least_dangerous(cards, self._s)
                why = f"least_dangerous_blacklisted:{card.theme['name'] if card.theme else card.text}"
            x, y, label = card.x, CARD_Y, f"theme_pack:drag {why}"
            self.picks.append(card.theme["name"] if card.theme else card.text)
        elif self._s.theme_blacklist:  # 讀不到卡名就無法避開黑名單（自動工廠）：停下，不盲拖
            return Stop(TerminationReason.UNKNOWN, "theme_pack:titles_unreadable_with_blacklist")
        else:
            idx, why = pick_pack(None, self._s.theme_whitelist, self._s.theme_blacklist)
            x, y = CARD_CENTERS[idx]
            label = f"theme_pack:drag_card_{idx + 1} ({why})"
        self.on_resume()  # 同一個實例每層共用：下一層重新等卡名
        return Act(
            ActionKind.DRAG, label,
            left_scene("theme_pack", timeout=10.0, description="theme_pack_drag->next"),
            point=(x, y), point2=(x, y + DRAG_DY), duration=DRAG_SECONDS, retryable=True,
        )
