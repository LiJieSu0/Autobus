"""最小 wikitext 樣板解析：{{name|a|k=v}}，支援巢狀 {{ }} 與 [[ ]]。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class Template:
    name: str
    positional: list[str] = field(default_factory=list)
    named: dict[str, str] = field(default_factory=dict)
    raw: str = ""


def _split_top_level(body: str) -> list[str]:
    parts, depth_t, depth_l, cur, i = [], 0, 0, [], 0
    while i < len(body):
        two = body[i:i + 2]
        if two == "{{":
            depth_t += 1; cur.append(two); i += 2; continue
        if two == "}}":
            depth_t -= 1; cur.append(two); i += 2; continue
        if two == "[[":
            depth_l += 1; cur.append(two); i += 2; continue
        if two == "]]":
            depth_l -= 1; cur.append(two); i += 2; continue
        ch = body[i]
        if ch == "|" and depth_t == 0 and depth_l == 0:
            parts.append("".join(cur)); cur = []
        else:
            cur.append(ch)
        i += 1
    parts.append("".join(cur))
    return parts


def parseTemplateBody(body: str, raw: str = "") -> Template:
    parts = _split_top_level(body)
    tpl = Template(name=parts[0].strip(), raw=raw)
    for p in parts[1:]:
        m = re.match(r"\s*([A-Za-z0-9_ ]+?)\s*=(.*)", p, re.S)
        if m:
            tpl.named[m.group(1).strip()] = m.group(2).strip()
        else:
            tpl.positional.append(p.strip())
    return tpl


def findTemplates(text: str, name: str | None = None) -> list[Template]:
    """找出最外層樣板（可用 name 篩選，不分大小寫）。巢狀者位於 named/positional 的字串內。"""
    out: list[Template] = []
    i, n = 0, len(text)
    while i < n - 1:
        if text[i:i + 2] != "{{":
            i += 1
            continue
        depth, j = 0, i
        while j < n - 1:
            two = text[j:j + 2]
            if two == "{{":
                depth += 1; j += 2
            elif two == "}}":
                depth -= 1; j += 2
                if depth == 0:
                    break
            else:
                j += 1
        if depth != 0:
            break
        tpl = parseTemplateBody(text[i + 2:j - 2], text[i:j])
        if name is None or tpl.name.lower() == name.lower():
            out.append(tpl)
        i = j
    return out


def innerTemplates(text: str, name: str | None = None) -> list[Template]:
    """遞迴找出所有層級的樣板。"""
    result: list[Template] = []
    for t in findTemplates(text, None):
        if name is None or t.name.lower() == name.lower():
            result.append(t)
        inner = "|".join(list(t.named.values()) + t.positional)
        result += innerTemplates(inner, name)
    return result


_TAG = re.compile(r"<br\s*/?>", re.I)
_STAT = re.compile(r"\{\{\s*StatCon\s*\|([^|}]*)(?:\|([^}]*))?\}\}", re.I)
_LINK = re.compile(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]")


def plainText(s: str) -> str:
    """去除 wikitext 標記，留可讀文字（StatCon 取其值或名稱）。"""
    s = _TAG.sub(" ", s)
    s = re.sub(r"\{\{\s*StatusEffect\s*\|([^|}]*)[^}]*\}\}", lambda m: m.group(1).strip(), s, flags=re.I)
    s = _STAT.sub(lambda m: (m.group(2) or m.group(1)).strip(), s)
    s = re.sub(r"\{\{[^{}|]*\|([^{}]*)\}\}", lambda m: m.group(1).split("|")[-1], s)
    s = _LINK.sub(r"\1", s)
    s = re.sub(r"'{2,}", "", s)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", s).strip()
