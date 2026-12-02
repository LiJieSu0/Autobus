"""鏡牢事件：解析 Abnormality 頁內的 {{AbEvent}} / {{Choice}} / {{SkillCheck}}。"""
from __future__ import annotations

import re

from .classify import classifyResult
from .gifts import slugify
from .wikitext import findTemplates, innerTemplates, plainText

MD_EVENT_NAME = "mirror dungeon event"


def _num(s: str | None):
    if s is None or not s.strip():
        return None
    try:
        f = float(s.strip().rstrip("%"))
    except ValueError:
        return None
    return int(f) if f.is_integer() else f


def _result(raw: str | None, name_index: dict[str, str]) -> dict | None:
    if raw is None or not raw.strip():
        return None
    c = classifyResult(raw)
    gift_ids = [name_index[n] for n in c.pop("gift_names") if n in name_index]
    return {"text": plainText(raw), **c, "gift_ids": gift_ids}


def parseChoice(choice, name_index: dict[str, str]) -> dict:
    n = choice.named
    story = n.get("story", "")
    checks = innerTemplates(story, "SkillCheck")
    opt = {
        "id": n.get("id", ""),
        "prev": n.get("prev"),
        "nest_level": _num(n.get("nestlevel") or n.get("nestlvl")),
        "text": plainText(n.get("choice", "")),
        "desc": plainText(n.get("desc", "")),
        "check": None,
        "result": _result(n.get("result"), name_index),
        "pass_result": None,
        "fail_result": None,
    }
    if checks:
        sc = checks[0].named
        opt["check"] = {
            "sins": [plainText(sc[k]).lower() for k in ("sin1", "sin2", "sin3") if sc.get(k)],
            "advantage": _num(sc.get("adv")),
            "disadvantage": _num(sc.get("disadv")),
            "pass_prob": _num(sc.get("passprob")),
            "condition": plainText(sc.get("condition", "")) or None,
            "prompt": plainText(sc.get("prompt", "")),
        }
        opt["pass_result"] = _result(sc.get("passresult"), name_index)
        opt["fail_result"] = _result(sc.get("failresult"), name_index)
        opt["pass_text"] = plainText(sc.get("passtext", ""))
        opt["fail_text"] = plainText(sc.get("failtext", ""))
    else:
        opt["story_text"] = plainText(story)
    return opt


def parseEventPage(title: str, wikitext: str, name_index: dict[str, str]) -> list[dict]:
    """一頁可能有多個 AbEvent，只取 eventname 為 Mirror Dungeon Event 者。"""
    info = (findTemplates(wikitext, "AbnoInfo") or [None])[0]
    abno = info.named if info else {}
    events = []
    for tpl in findTemplates(wikitext, "AbEvent"):
        if tpl.named.get("eventname", "").strip().lower() != MD_EVENT_NAME:
            continue
        options = []
        keys = sorted((k for k in tpl.named if re.fullmatch(r"choice\d+", k)),
                      key=lambda k: int(k[6:]))
        for k in keys:
            for ch in findTemplates(tpl.named[k], "Choice"):
                options.append(parseChoice(ch, name_index))
        if not options:
            continue
        events.append({
            "id": slugify(title) + ("" if not events else f"_{len(events) + 1}"),
            "page": title,
            "name": abno.get("name") or abno.get("title") or title,
            "krtitle": abno.get("krtitle"),
            "location": plainText(abno.get("location", "")) or None,
            "story": plainText(tpl.named.get("story", "")),
            "options": options,
            "gift_ids": sorted({g for o in options for r in (o["result"], o["pass_result"], o["fail_result"])
                                if r for g in r["gift_ids"]}),
        })
    return events
