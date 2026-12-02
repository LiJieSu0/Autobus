"""同步流程：抓取 → 解析 → 與舊 JSON 比較 → 寫出 resources/catalog/。"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .client import WikiClient
from .diffing import diffRecords
from .events import parseEventPage
from .gifts import applyFusion, buildNameIndex, parseFusion, parseGifts
from .icons import downloadGiftIcons
from .themes import parseEnemyNames, parseNormalThemes

GIFT_MODULE = "Module:EgoGift/data"
FUSION_PAGE = "List of E.G.O Gifts/Fusion"
THEMES_PAGE = "List of Floor Themes"
ENEMY_MODULE = "Module:EnBox/data"
LICENSE = {
    "license": "CC BY-SA 4.0",
    "license_url": "https://creativecommons.org/licenses/by-sa/4.0/",
    "attribution": "Data from the Limbus Company Wiki (limbuscompany.wiki.gg) contributors, CC BY-SA 4.0.",
    "source_url": "https://limbuscompany.wiki.gg/",
    "note": "Game text and icons are property of Project Moon; icons are not redistributed in this repo.",
}


def defaultCatalogDir() -> Path:
    return Path(__file__).resolve().parents[3] / "resources" / "catalog"


def buildCatalog(client: WikiClient, log=print) -> dict:
    warnings: list[str] = []
    revisions: dict = {}

    lua, rev = client.page_content(GIFT_MODULE)
    revisions[GIFT_MODULE] = rev
    gifts = parseGifts(lua)
    index = buildNameIndex(gifts)
    log(f"gifts: {len(gifts)}")

    try:
        text, rev = client.page_content(FUSION_PAGE)
        revisions[FUSION_PAGE] = rev
        recipes, unknown = parseFusion(text, index)
        applyFusion(gifts, recipes)
        warnings += [f"fusion: unknown gift name {n}" for n in sorted(set(unknown))]
    except Exception as e:  # 單頁失敗不中斷整體
        warnings.append(f"fusion page failed: {e}")

    events: list[dict] = []
    event_revs: dict[str, int] = {}
    try:
        titles = client.search_pages('insource:"AbEvent"')
    except Exception as e:
        titles = []
        warnings.append(f"event search failed: {e}")
    for i, title in enumerate(titles, 1):
        try:
            text, rev = client.page_content(title)
            found = parseEventPage(title, text, index)
            if found:
                event_revs[title] = rev
            events += found
        except Exception as e:
            warnings.append(f"event page {title!r} failed: {e}")
        if i % 25 == 0:
            log(f"events: {i}/{len(titles)} pages")
    revisions["event_pages"] = event_revs

    themes: list[dict] = []
    try:
        enemy_lua, rev = client.page_content(ENEMY_MODULE)
        revisions[ENEMY_MODULE] = rev
        enemies = parseEnemyNames(enemy_lua)
    except Exception as e:
        enemies = {}
        warnings.append(f"enemy module failed: {e}")
    try:
        text, rev = client.page_content(THEMES_PAGE)
        revisions[THEMES_PAGE] = rev
        themes, w = parseNormalThemes(text, enemies, index)
        warnings += w
    except Exception as e:
        warnings.append(f"themes page failed: {e}")

    meta = {
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "revisions": revisions,
        "counts": {"gifts": len(gifts), "events": len(events), "themes": len(themes),
                   "event_options": sum(len(e["options"]) for e in events)},
        "warnings": warnings,
        **LICENSE,
    }
    return {"gifts": gifts, "events": events, "themes": themes, "meta": meta}


def _load(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def diffAgainstDisk(catalog: dict, out_dir: Path) -> dict[str, dict]:
    return {name: diffRecords(_load(out_dir / f"{name}.json"), catalog[name])
            for name in ("gifts", "events", "themes")}


def writeCatalog(catalog: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in ("gifts", "events", "themes"):
        data = sorted(catalog[name], key=lambda r: r["id"])
        (out_dir / f"{name}.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (out_dir / "meta.json").write_text(
        json.dumps(catalog["meta"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def sync(out_dir: Path | None = None, icons: bool = True, client: WikiClient | None = None,
         log=print) -> dict:
    """完整同步。回傳 {'diff', 'meta', 'icons'}。"""
    out_dir = out_dir or defaultCatalogDir()
    client = client or WikiClient()
    catalog = buildCatalog(client, log)
    report = diffAgainstDisk(catalog, out_dir)
    writeCatalog(catalog, out_dir)
    icon_result = None
    if icons:
        icon_result = downloadGiftIcons(client, catalog["gifts"], out_dir / "icons" / "gifts")
        if icon_result["missing"]:
            catalog["meta"]["warnings"].append(
                f"icons missing for {len(icon_result['missing'])} gifts")
            writeCatalog(catalog, out_dir)
    return {"diff": report, "meta": catalog["meta"], "icons": icon_result}


def diffOnly(out_dir: Path | None = None, client: WikiClient | None = None, log=print) -> dict:
    """抓取最新資料與磁碟 JSON 比較，不寫檔。"""
    out_dir = out_dir or defaultCatalogDir()
    catalog = buildCatalog(client or WikiClient(), log)
    return {"diff": diffAgainstDisk(catalog, out_dir), "meta": catalog["meta"]}
