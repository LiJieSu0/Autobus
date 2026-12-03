"""EGO 飾品三選一的決策（純函式）：辨識（圖示比對）＋關鍵字評分。尚未接到場景（等實機遇到飾品選擇畫面）。

識別：把裁切框縮成圖示大小，與 resources/catalog/icons/gifts/<id>.png 逐一做正規化相關比對，取最高分
（低於 MIN_SCORE 視為認不出）。評分：catalog 的 keyword 對照設定的權重（其他＝other）。
全部認不出就選第一個，理由帶 fallback。"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from limbus_auto.config.schema import keyword_weight
from limbus_auto.imaging.imageio import read_image
from limbus_auto.perception.factory import PROJECT_ROOT

CATALOG = PROJECT_ROOT / "resources" / "catalog"
ICON_SIZE = 48
MIN_SCORE = 0.55


@dataclass(frozen=True)
class GiftChoice:
    index: int
    gift_id: str | None
    score: int
    reason: str


@lru_cache(maxsize=1)
def load_gifts(catalog: Path = CATALOG) -> dict[str, dict]:
    data = json.loads((catalog / "gifts.json").read_text(encoding="utf-8"))
    return {g["id"]: g for g in data}


def _prep(img: np.ndarray) -> np.ndarray:
    if img.ndim == 3 and img.shape[2] == 4:  # 透明底圖示：貼黑底
        a = img[:, :, 3:4].astype(np.float32) / 255
        img = (img[:, :, :3] * a).astype(np.uint8)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    return cv2.resize(gray, (ICON_SIZE, ICON_SIZE), interpolation=cv2.INTER_AREA).astype(np.float32)


@lru_cache(maxsize=1)
def _icon_bank(icon_dir: Path = CATALOG / "icons" / "gifts") -> tuple[tuple[str, ...], np.ndarray]:
    ids, mats = [], []
    for f in sorted(icon_dir.glob("*.png")):
        img = read_image(f, cv2.IMREAD_UNCHANGED)
        if img is None:
            continue
        m = _prep(img)
        m = m - m.mean()
        n = np.linalg.norm(m)
        if n < 1e-3:
            continue
        ids.append(f.stem)
        mats.append((m / n).ravel())
    return tuple(ids), np.stack(mats)


def identify_gift(crop_bgr: np.ndarray) -> tuple[str | None, float]:
    """回傳 (gift_id|None, 相關分數)。"""
    ids, bank = _icon_bank()
    q = _prep(crop_bgr)
    q = q - q.mean()
    n = np.linalg.norm(q)
    if n < 1e-3:
        return None, 0.0
    scores = bank @ (q / n).ravel()
    i = int(np.argmax(scores))
    return (ids[i], float(scores[i])) if scores[i] >= MIN_SCORE else (None, float(scores[i]))


def gift_score(gift_id: str | None, weights: dict[str, int]) -> int:
    if gift_id is None:
        return -1
    g = load_gifts().get(gift_id)
    if g is None:
        return -1
    return keyword_weight(weights, g.get("keyword"))


def pick_gift(crops: list[np.ndarray], weights: dict[str, int]) -> GiftChoice:
    """crops：各飾品圖示的裁切（左到右）。最高分者勝；同分取最左；全認不出選第一個（fallback）。"""
    if not crops:
        raise ValueError("no gift crops")
    ids = [identify_gift(c)[0] for c in crops]
    if all(i is None for i in ids):
        return GiftChoice(0, None, -1, "fallback:no_gift_recognised")
    scores = [gift_score(i, weights) for i in ids]
    best = max(range(len(crops)), key=lambda k: (scores[k], -k))
    detail = ",".join(f"{i}:{s}" for i, s in zip(ids, scores))
    return GiftChoice(best, ids[best], scores[best], f"scores=[{detail}]")


def pick_by_names(names: list[str], weights: dict[str, int], n: int = 1,
                  owned: frozenset[int] = frozenset()) -> list[GiftChoice]:
    """三選一（OCR 卡名版）：names 為各卡標題（左到右）。回傳選中的前 n 張（高分優先、同分取左）。
    owned：卡片左上角有「Owned」的索引（已經有的飾品），排到最後（使用者 2026-12-02：Boss 後要選別的）。
    全部對不上 catalog 就取最左的 n 張（reason 帶 fallback）。"""
    from limbus_auto.perception.shop import match_gift_name  # 延遲 import：避免與 perception.shop 循環

    if not names:
        raise ValueError("no gift names")
    ids = [match_gift_name(nm, None)[0] for nm in names]
    if all(i is None for i in ids):
        order = sorted(range(len(names)), key=lambda k: (k in owned, k))[:n]
        return [GiftChoice(k, None, -1, f"fallback:no_gift_recognised owned={sorted(owned)}") for k in order]
    scores = [gift_score(i, weights) for i in ids]
    order = sorted(range(len(names)), key=lambda k: (k in owned, -scores[k], k))[:n]
    detail = ",".join(f"{nm}|{i}:{s}{'|owned' if k in owned else ''}"
                      for k, (nm, i, s) in enumerate(zip(names, ids, scores)))
    return [GiftChoice(k, ids[k], scores[k], f"scores=[{detail}]") for k in order]
