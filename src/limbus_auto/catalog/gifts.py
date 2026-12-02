"""EGO 飾品：解析 Module:EgoGift/data 與 /Fusion 頁。"""
from __future__ import annotations

import re

from .lua_table import parseLuaTable, sectionsByKey
from .wikitext import findTemplates, plainText

KEYWORDS = {"charge", "tremor", "bleed", "burn", "rupture", "sinking",
            "poise", "slash", "pierce", "blunt"}


def slugify(text: str) -> str:
    """飾品 key → 穩定 id。`+`/`++` → `_plus1`/`_plus2`，括號註記保留（legacy、md…）。"""
    s = text.replace("’", "").replace("'", "")
    s = re.sub(r"\+\+$", " plus2", s)
    s = re.sub(r"\+$", " plus1", s)
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").lower()
    return s


def normalizeKeyword(category: str | None) -> str:
    kw = (category or "").strip().lower()
    return kw if kw in KEYWORDS else "other"


def parseGifts(lua_src: str) -> list[dict]:
    data = parseLuaTable(lua_src)
    sections = sectionsByKey(lua_src)
    ids = {key: slugify(key) for key in data}
    gifts: list[dict] = []
    for key, g in data.items():
        if not isinstance(g, dict):
            continue
        m = re.match(r"^(.*?)(\+{1,2})?$", key)
        base_key, plus = m.group(1), m.group(2) or ""
        base_id = ids.get(base_key, slugify(base_key))
        legacy = "(Legacy" in key
        name = g.get("name", base_key)
        gifts.append({
            "id": ids[key],
            "key": key,
            "name": name,
            "base_id": base_id,
            "upgrade_level": len(plus),
            "max_upgrade": g.get("upgrade"),
            "legacy": legacy,
            "sin": g.get("sin"),
            "tier": g.get("tier"),
            "cost": g.get("cost"),
            "keyword": normalizeKeyword(g.get("category")),
            "category_raw": g.get("category"),
            "desc": plainText(g.get("desc", "")),
            "image": f"{g.get('imgname') or name} Gift.png",
            "section": sections.get(key, ""),
            "fusable": False,
            "fusion_recipes": [],
        })
    return gifts


def buildNameIndex(gifts: list[dict]) -> dict[str, str]:
    """名稱／key → id。key 精確優先；名稱重複時偏好非 legacy、非升級的條目。"""
    index: dict[str, str] = {}
    rank = lambda g: (g["legacy"], g["upgrade_level"], "(" in g["key"])
    for g in sorted(gifts, key=rank, reverse=True):
        index[g["name"]] = g["id"]
    for g in gifts:
        index[g["key"]] = g["id"]
    return index


def parseFusion(wikitext: str, name_index: dict[str, str]) -> tuple[list[dict], list[str]]:
    """回傳 ([{result, materials}], 無法對應的名稱)。每列最後一格為成品，其餘為素材。"""
    recipes: list[dict] = []
    unknown: list[str] = []
    for row in re.split(r"\n\|-", wikitext):
        names = [t.positional[0] for t in findTemplates(row, "GiftTT") if t.positional]
        if len(names) < 2:
            continue
        ids = []
        for n in names:
            gid = name_index.get(n)
            if gid is None:
                unknown.append(n)
                break
            ids.append(gid)
        else:
            if len(ids) >= 2:
                recipes.append({"result": ids[-1], "materials": ids[:-1]})
    return recipes, unknown


def applyFusion(gifts: list[dict], recipes: list[dict]) -> None:
    by_id = {g["id"]: g for g in gifts}
    for r in recipes:
        g = by_id.get(r["result"])
        if g is None:
            continue
        g["fusable"] = True
        if r["materials"] not in g["fusion_recipes"]:
            g["fusion_recipes"].append(r["materials"])
