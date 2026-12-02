"""商店感知（OCR）：目前 Cost、貨架上的飾品（名稱＋價格＋已購標記）。

OCR 名稱對 catalog 的 gifts.json 做正規化＋模糊比對；價格與 catalog 價格相符當作佐證。
圖示比對（gift_pick）在商店上不可靠（商店圖示有底框／階級標記，與 wiki 圖示構圖不同，實機相關分數 < 0.5），
所以商店以名稱 OCR 為主。座標為 live 2026-12-02 1920 基準：貨架第 n 欄名稱中心 x 約 937+230*n，列距 228。"""
from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from limbus_auto.perception.view import View
from limbus_auto.workflows.gift_pick import load_gifts

COST_ROI = (860, 175, 150, 60)
SHELF_ROI = (780, 320, 1000, 500)
HEAL_PRICE_ROI = (230, 745, 150, 40)
ICON_DY = 114  # 名稱行中心往上到圖示中心（live 實測：名稱行 y≈511、圖示中心 y≈397）
MIN_NAME_RATIO = 0.84
COL_TOL = 110


@dataclass(frozen=True)
class ShelfItem:
    name_text: str
    gift_id: str | None
    price: int | None
    click: tuple[float, float]  # 圖示中心（點它開購買確認框）
    purchased: bool = False
    match_ratio: float = 0.0


def norm_name(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def parse_int(text: str) -> int | None:
    digits = re.sub(r"\D", "", text)
    return int(digits) if digits else None


def match_gift_name(text: str, price: int | None, gifts: dict[str, dict] | None = None) -> tuple[str | None, float]:
    """OCR 名稱 → (gift_id|None, 相似度)。同名多版本時優先價格相符、非 legacy。"""
    gifts = gifts if gifts is not None else load_gifts()
    q = norm_name(text)
    if len(q) < 3:
        return None, 0.0
    exact_only = len(q) < 4  # 短名（實機 run 2：流血飾品「Awe」被當成未知）只接受完全相同，避免模糊比對亂配
    best: tuple | None = None
    for gid, g in gifts.items():
        n = norm_name(g.get("name", ""))
        if not n or (exact_only and n != q):
            continue
        ratio = 1.0 if n == q else SequenceMatcher(None, q, n).ratio()
        if ratio < MIN_NAME_RATIO:
            continue
        key = (round(ratio, 3), int(price is not None and g.get("cost") == price), int(not g.get("legacy")),
               -int(g.get("upgrade_level") or 0), gid)
        if best is None or key > best:
            best = key
    return (best[-1], best[0]) if best else (None, 0.0)


def read_cost(view: View) -> int | None:
    lines = view.ocr(COST_ROI, 0.3)
    nums = [parse_int(l.text) for l in sorted(lines, key=lambda l: -l.box[2])]
    return next((n for n in nums if n is not None), None)


def read_heal_price(view: View) -> int | None:
    lines = view.ocr(HEAL_PRICE_ROI, 0.3)
    return next((n for n in (parse_int(l.text) for l in lines) if n is not None), None)


def parse_shelf(lines: list, gifts: dict[str, dict] | None = None) -> list[ShelfItem]:
    """OCR 行（有 .text .box .score）→ 貨架飾品。名稱行：含 >=3 字母；價格行：與名稱同欄、在其上方 15~80px 的數字。"""
    names = [l for l in lines if sum(c.isalpha() for c in l.text) >= 3 and l.box[1] > 470 and "purchased" not in l.text.lower()]
    purchased = [l for l in lines if "purchased" in norm_name(l.text)]
    items: list[ShelfItem] = []
    for nl in sorted(names, key=lambda l: (l.box[1] // 60, l.box[0])):
        cx, cy = nl.box[0] + nl.box[2] / 2, nl.box[1] + nl.box[3] / 2
        price = None
        for cl in lines:
            ccx, ccy = cl.box[0] + cl.box[2] / 2, cl.box[1] + cl.box[3] / 2
            if cl is nl or abs(ccx - cx) > COL_TOL or not (15 <= cy - ccy <= 80):
                continue
            price = parse_int(cl.text)
            if price is not None:
                break
        gid, ratio = match_gift_name(nl.text, price, gifts)
        if gid is not None:  # 價格 OCR 偶爾掉位（146 讀成 14）：名稱已對上 catalog 就以 catalog 價為準
            cat_cost = (gifts if gifts is not None else load_gifts()).get(gid, {}).get("cost")
            if isinstance(cat_cost, int) and cat_cost != price:
                price = cat_cost
        is_purchased = any(abs(p.box[0] + p.box[2] / 2 - cx) <= COL_TOL and 100 <= cy - (p.box[1] + p.box[3] / 2) <= 220
                           for p in purchased)
        items.append(ShelfItem(nl.text, gid, price, (cx, cy - ICON_DY), is_purchased, ratio))
    return items


def read_shelf(view: View) -> list[ShelfItem]:
    return parse_shelf(view.ocr(SHELF_ROI, 0.3))
