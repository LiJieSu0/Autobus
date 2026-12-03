"""主題包選擇：OCR 卡名 → catalog 主題 → 白名單 > 專屬飾品關鍵字分數 > 最左，黑名單排除；
把選中的卡片從中心往下拖曳（遊戲提示 "Select a Pack And Pull"）。

卡片數量會隨星光變動（3～5 張、互相重疊），所以點擊 x 取卡名文字的中心。讀不到任何卡名時退回最左卡。
"Refresh" 絕不點。"""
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
from limbus_auto.workflows.common import left_scene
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
    """白名單 > 專屬飾品關鍵字分數高 > 左；黑名單（catalog 名稱或 OCR 文字）排除。"""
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
    best = max(allowed, key=lambda c: (theme_score(c.theme, s.keyword_weights), -c.x))
    skipped = [name(c) for c in cards if c not in allowed]
    return best, f"score={theme_score(best.theme, s.keyword_weights)}:{name(best)}" + (f" skipped={skipped}" if skipped else "")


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


class ThemePackWorkflow:
    def __init__(self, settings: Settings | None = None) -> None:
        self._s = settings or Settings()
        self.on_resume()

    def on_resume(self) -> None:
        self._waits = 0
        self._last_titles: list[str] | None = None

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
        if cards:
            card, why = choose_card(cards, self._s)
            if card is None:
                return Stop(TerminationReason.UNKNOWN, f"theme_pack:{why}")
            x, y, label = card.x, CARD_Y, f"theme_pack:drag {why}"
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
