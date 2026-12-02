"""事件結果粗分類。

規則（raw wikitext 上判斷，StatCon 樣板的第一參數標示效果種類）：
- 正面訊號：gift* 樣板（拿到飾品；若後文 40 字內有 lost/removed 等則改計負面）、
  spheal/hpheal/allheal（回復）、miscbuff/miscpos、"Cost N gained" 之類資源獲得。
- 負面訊號：hplose/splose/alllose（扣血／扣 SP）、miscdebuff、minsp。
- 只有正面 → positive；只有負面 → negative；兩者皆無或兩者皆有（混合）→ neutral。
  gains/losses 旗標另外保留，供決策層自行判斷混合情形。
- `combat`（要打一場）本身為 neutral；Nothing happened → neutral。
"""
from __future__ import annotations

import re

_STATCON = re.compile(r"\{\{\s*StatCon\s*\|\s*([^|}]+?)\s*(?:\|([^}]*))?\}\}", re.I)
_LOSE_WORDS = re.compile(r"\b(lost|loses|lose|removed|destroyed|stolen|taken away)\b", re.I)
_RESOURCE = re.compile(r"\b(cost|resource|resources)\b[^.<]{0,30}\b(gain|gained|obtained|earned|received)\b"
                       r"|\b(gain|gained|obtained|earned|received)\b[^.<]{0,30}\b(cost|resources?)\b", re.I)

_POS_KINDS = ("spheal", "hpheal", "allheal", "miscbuff", "miscpos")
_NEG_KINDS = ("hplose", "splose", "alllose", "miscdebuff", "minsp")


def classifyResult(raw: str) -> dict:
    gains = losses = False
    gift_names: list[str] = []
    for m in _STATCON.finditer(raw):
        kind = m.group(1).lower()
        if kind in _POS_KINDS:
            gains = True
        elif kind in _NEG_KINDS:
            losses = True
        elif kind.startswith("gift") and m.group(2):
            gift_names.append(m.group(2).split("|")[-1].strip())
            after = raw[m.end():m.end() + 40]
            before = raw[max(0, m.start() - 40):m.start()]
            if _LOSE_WORDS.search(after) or _LOSE_WORDS.search(before):
                losses = True
            else:
                gains = True
    if _RESOURCE.search(raw):
        gains = True
    if gains and not losses:
        outcome = "positive"
    elif losses and not gains:
        outcome = "negative"
    else:
        outcome = "neutral"
    return {"outcome": outcome, "gains": gains, "losses": losses, "gift_names": gift_names}
