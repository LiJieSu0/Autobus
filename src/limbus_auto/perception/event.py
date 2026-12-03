"""事件選項感知：OCR 選項卡（標題＋說明）→ 結構化選項，並對 events.json 找出事件。

選項卡位置為 live 2026-12-02 的 Choices 清單（1920 基準）：右側 x 1030..1760，一次可見約 3 張，可捲動。
說明文字（desc）與 catalog 的 option.desc 同文，所以即使事件不在 catalog 也能由說明判斷
（「Select to gain a Bleed E.G.O Gift」「Select for a 50% chance ...」「Pass to gain ... Advantage check」）。"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from limbus_auto.perception.factory import PROJECT_ROOT
from limbus_auto.perception.view import View

CHOICES_ROI = (1030, 250, 730, 520)
NEW_CARD_GAP = 80  # 相鄰 OCR 行的 y 間距超過此值視為下一張選項卡
KEYWORDS = ("charge", "tremor", "bleed", "burn", "rupture", "sinking", "poise", "slash", "pierce", "blunt")
NEGATIVE_WORDS = ("lose", "damage", "-", "decrease", "sacrifice", "takes", "taken")
EVENTS_JSON = PROJECT_ROOT / "resources" / "catalog" / "events.json"


@dataclass(frozen=True)
class EventOption:
    title: str
    desc: str
    click: tuple[float, float]
    judged: bool  # 需要判定（check）或機率／戰鬥結果
    rate: float | None  # 說明裡的 N% 或 catalog pass_prob
    keyword: str | None  # 得到的飾品關鍵字（'keywordless' 表示無關鍵字）；沒有飾品為 None
    gains: bool  # 說明看得出有正面收穫（飾品／治療／資源）
    negative: bool


def squash(text: str) -> str:
    return re.sub(r"[^a-z0-9%&.]", "", text.lower())


def parse_desc(desc: str) -> dict:
    s = squash(desc)
    rate = None
    m = re.search(r"(\d+(?:\.\d+)?)%", s)
    if m:
        rate = float(m.group(1))
    judged = ("check" in s) or (rate is not None) or ("depending" in s) or ("win" in s and "battle" in s) or ("combat" in s)
    keyword = None
    if "gift" in s:
        if "keywordless" in s:
            keyword = "keywordless"
        else:
            keyword = next((k for k in KEYWORDS if k in s), None)
    gains = "gain" in s or "heal" in s or "earn" in s or "obtain" in s
    # 收益與負面分開記（Codex 審查 #15：「Gain …; take damage」不能算無判定正面）；「Damage Up」是增益狀態
    neg_text = s.replace("damageup", "")
    negative = any(w in neg_text for w in NEGATIVE_WORDS if w != "-")
    return {"judged": judged, "rate": rate, "keyword": keyword, "gains": gains, "negative": negative}


def read_options(view: View) -> list[EventOption]:
    lines = sorted(view.ocr(CHOICES_ROI, 0.3), key=lambda l: l.box[1])
    cards: list[list] = []
    last_y = None
    for l in lines:
        if last_y is None or l.box[1] - last_y > NEW_CARD_GAP:
            cards.append([])
        cards[-1].append(l)
        last_y = l.box[1]
    out = []
    for c in cards:
        title = c[0].text
        desc = " ".join(l.text for l in c[1:])
        p = parse_desc(desc)
        out.append(EventOption(title, desc, (1390.0, c[0].box[1] + 30.0), p["judged"], p["rate"],
                               p["keyword"], p["gains"], p["negative"]))
    return out


@lru_cache(maxsize=1)
def load_events(path: Path = EVENTS_JSON) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def find_event(titles: list[str], events: list[dict] | None = None) -> tuple[dict | None, int]:
    """以可見選項標題對 catalog：回傳 (事件|None, 命中選項數)。至少命中 2 個（只有 1 個選項可見時要 1 個且唯一）。"""
    events = events if events is not None else load_events()
    want = [squash(t) for t in titles if len(squash(t)) >= 6]
    best, best_hits = None, 0
    for ev in events:
        have = [squash(o.get("text", "")) for o in ev.get("options", [])]
        hits = sum(1 for w in want if any(h == w or (len(w) >= 10 and h.startswith(w[:-1])) or
                                          SequenceMatcher(None, w, h[: len(w) + 3]).ratio() >= 0.88 for h in have))
        if hits > best_hits:
            best, best_hits = ev, hits
    need = 2 if len(want) >= 2 else 1
    return (best, best_hits) if best_hits >= need else (None, best_hits)


RATE_LEVELS = (("very_high", "event.rate_very_high"), ("high", "event.rate_high"), ("normal", "event.rate_normal"),
               ("low", "event.rate_low"), ("very_low", "event.rate_very_low"))
RATE_RANK = {name: 4 - i for i, (name, _) in enumerate(RATE_LEVELS)}  # very_high=4 .. very_low=0
RATE_MIN_SCORE = 0.8
PORTRAIT_DY = 80.0  # 成功率標籤中心往下到頭像中心（live：標籤 y≈927、頭像 y≈1000）


@dataclass(frozen=True)
class SinnerRate:
    level: str
    center_x: float
    click: tuple[float, float]
    score: float


def read_sinner_rates(view: View) -> list[SinnerRate]:
    """判定頁每位罪人頭像上方的成功率標籤（Very High…Very Low），由左到右。
    「High」範本會命中「Very High」標籤的右半，所以同一欄重疊的命中取最寬者（Very High 贏過 High）。"""
    hits = []
    for level, tid in RATE_LEVELS:
        for m in view.find_all(tid, threshold=RATE_MIN_SCORE):
            hits.append((level, m))
    hits.sort(key=lambda h: (-h[1].box[2], -h[1].score))  # 寬者優先，再看分數
    kept: list[tuple[str, object]] = []
    for level, m in hits:
        x0, x1 = m.box[0], m.box[0] + m.box[2]
        if any(min(x1, k.box[0] + k.box[2]) - max(x0, k.box[0]) > 0.3 * min(m.box[2], k.box[2]) for _, k in kept):
            continue
        kept.append((level, m))
    out = []
    for level, m in kept:
        cx = m.box[0] + m.box[2] / 2
        out.append(SinnerRate(level, cx, (cx, m.box[1] + m.box[3] / 2 + PORTRAIT_DY), m.score))
    return sorted(out, key=lambda r: r.center_x)


def best_sinner(rates: list[SinnerRate]) -> SinnerRate | None:
    """成功率最高者；同級取最左。"""
    if not rates:
        return None
    return max(rates, key=lambda r: (RATE_RANK[r.level], -r.center_x))
