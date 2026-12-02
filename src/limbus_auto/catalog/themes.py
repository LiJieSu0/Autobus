"""主題包：解析 List of Floor Themes 表格與 Module:EnBox/data（Boss 名稱）。"""
from __future__ import annotations

import re

from .gifts import slugify
from .lua_table import parseLuaTable
from .wikitext import findTemplates

_ROW_LINK = re.compile(r"\[\[(?!File:)([^\]|]*Theme Pack[^\]|]*)\|(?:<[^>]+>)*([^<\]]+)")


def parseFloors(cell: str) -> list[int]:
    """'1F-2F' → [1,2]；'3F' → [3]；'-' → []。"""
    nums = [int(x) for x in re.findall(r"(\d+)\s*F", cell)]
    if len(nums) >= 2 and "-" in cell:
        return list(range(nums[0], nums[-1] + 1))
    return sorted(set(nums))


def _cells(row: str) -> list[str]:
    cells: list[str] = []
    for line in row.split("\n"):
        if line.startswith("|") and not line.startswith(("|-", "|}")):
            cells.append(line[1:])
        elif cells and not line.startswith(("!", "|-", "|}")):
            cells[-1] += "\n" + line
    return cells


def parseEnemyNames(lua_src: str) -> dict[str, str]:
    data = parseLuaTable(lua_src)
    return {str(k): v.get("name", "") for k, v in data.items() if isinstance(v, dict)}


def parseNormalThemes(wikitext: str, enemy_names: dict[str, str],
                      gift_index: dict[str, str]) -> tuple[list[dict], list[str]]:
    themes: list[dict] = []
    warnings: list[str] = []
    for row in re.split(r"\n\|-", wikitext):
        cells = _cells(row)
        if len(cells) < 6:
            continue
        m = _ROW_LINK.search(cells[0])
        if not m:
            continue
        page, name = m.group(1).strip(), m.group(2).strip()
        floors = parseFloors(cells[1])
        if not floors:
            continue  # 普通鏡牢不出現
        boss_ids = [t.positional[0] for t in findTemplates(cells[4], "EnBox") if t.positional]
        gifts, gift_ids = [], []
        for t in findTemplates(cells[5], "MiniGiftTT"):
            if not t.positional:
                continue
            gifts.append(t.positional[0])
            gid = gift_index.get(t.positional[0])
            if gid:
                gift_ids.append(gid)
            else:
                warnings.append(f"theme {name}: unknown gift {t.positional[0]}")
        themes.append({
            "id": slugify(name),
            "name": name,
            "page": page,
            "floors": floors,
            "floor_length": cells[3].strip(),
            "boss_ids": boss_ids,
            "bosses": [enemy_names.get(b, b) for b in boss_ids],
            "gift_names": gifts,
            "gift_ids": gift_ids,
        })
    return themes, warnings
