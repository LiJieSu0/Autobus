"""解析 MediaWiki Scribunto 資料模組的 Lua 表（`return { ["k"] = { a = "x", n = 1 }, ... }`）。

只支援資料表會用到的子集：字串（含跳脫）、數字、true/false/nil、巢狀表、註解。
"""
from __future__ import annotations

import re

_NUM = re.compile(r"-?\d+(?:\.\d+)?")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ESC = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "'": "'"}


class LuaParseError(ValueError):
    pass


class _Parser:
    def __init__(self, src: str):
        self.s = src
        self.i = 0

    def ws(self) -> None:
        s = self.s
        while self.i < len(s):
            if s[self.i].isspace():
                self.i += 1
            elif s.startswith("--[[", self.i):
                end = s.find("]]", self.i)
                self.i = len(s) if end < 0 else end + 2
            elif s.startswith("--", self.i):
                end = s.find("\n", self.i)
                self.i = len(s) if end < 0 else end + 1
            else:
                break

    def string(self) -> str:
        q = self.s[self.i]
        self.i += 1
        out = []
        while self.i < len(self.s):
            c = self.s[self.i]
            if c == "\\":
                nxt = self.s[self.i + 1]
                out.append(_ESC.get(nxt, nxt))
                self.i += 2
            elif c == q:
                self.i += 1
                return "".join(out)
            else:
                out.append(c)
                self.i += 1
        raise LuaParseError("unterminated string")

    def value(self):
        self.ws()
        c = self.s[self.i]
        if c in "\"'":
            return self.string()
        if c == "{":
            return self.table()
        m = _NUM.match(self.s, self.i)
        if m:
            self.i = m.end()
            f = float(m.group())
            return int(f) if f.is_integer() and "." not in m.group() else f
        m = _IDENT.match(self.s, self.i)
        if m:
            self.i = m.end()
            return {"true": True, "false": False, "nil": None}.get(m.group(), m.group())
        raise LuaParseError(f"unexpected char {c!r} at {self.i}")

    def table(self):
        assert self.s[self.i] == "{"
        self.i += 1
        result: dict = {}
        arr: list = []
        while True:
            self.ws()
            c = self.s[self.i]
            if c == "}":
                self.i += 1
                return result if result or not arr else arr
            if c in ",;":
                self.i += 1
                continue
            if c == "[":
                self.i += 1
                key = self.value()
                self.ws()
                if self.s[self.i] != "]":
                    raise LuaParseError(f"expected ] at {self.i}")
                self.i += 1
                self.ws()
                self.expect("=")
                result[key] = self.value()
                continue
            m = _IDENT.match(self.s, self.i)
            if m and re.match(r"\s*=(?!=)", self.s[m.end():m.end() + 8]):
                self.i = m.end()
                self.ws()
                self.expect("=")
                result[m.group()] = self.value()
                continue
            arr.append(self.value())

    def expect(self, ch: str) -> None:
        self.ws()
        if self.s[self.i] != ch:
            raise LuaParseError(f"expected {ch!r} at {self.i}")
        self.i += 1


def parseLuaTable(src: str) -> dict:
    """解析 `return { ... }` 模組內容，回傳 dict。"""
    p = _Parser(src)
    p.ws()
    if src.startswith("return", p.i):
        p.i += len("return")
    p.ws()
    if p.i >= len(src) or src[p.i] != "{":
        raise LuaParseError("no table found")
    value = p.table()
    if not isinstance(value, dict):
        raise LuaParseError("top-level table is not a mapping")
    return value


def sectionsByKey(src: str) -> dict[str, str]:
    """每個頂層 `["key"] = ` 前最近的 `--註解` 作為分段名稱（來源／賽季）。"""
    out: dict[str, str] = {}
    section = ""
    for line in src.splitlines():
        t = line.strip()
        if t.startswith("--"):
            section = t.lstrip("-").strip()
            continue
        m = re.match(r'\["((?:[^"\\]|\\.)*)"\]\s*=', t)
        if m:
            out[m.group(1).replace('\\"', '"')] = section
    return out
