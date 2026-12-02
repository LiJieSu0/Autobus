from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import cv2
import numpy as np

from limbus_auto.imaging.context import FrameContext
from limbus_auto.imaging.imageio import read_image

Rect = tuple[int, int, int, int]  # x, y, w, h（base 1920x1080 座標）

FULL_ROI: Rect = (0, 0, 1920, 1080)
MAX_RAW_CANDIDATES = 300
COLOR_MIN_DEFAULT = 0.7


@dataclass(frozen=True)
class Match:
    logical_id: str
    box: Rect
    score: float
    scale: float = 1.0
    color_score: float | None = None

    @property
    def center(self) -> tuple[int, int]:
        x, y, w, h = self.box
        return x + w // 2, y + h // 2


@dataclass(frozen=True)
class TemplateInfo:
    logical_id: str
    language: str
    category: str
    file: Path
    threshold: float
    roi: Rect


class Template:
    """已載入的範本：灰階（比對用）與彩色（驗證用）。"""

    def __init__(self, info: TemplateInfo, bgr: np.ndarray) -> None:
        self.info = info
        self.bgr = bgr
        self.gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        self.mean_bgr = bgr.reshape(-1, 3).mean(axis=0)


class TemplateLibrary:
    """讀 manifest.json，依語言（shared＋指定語言）提供範本；影像延遲載入。"""

    def __init__(self, root: Path | str, language: str = "en") -> None:
        self.root = Path(root)
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        self.language = language
        self._infos: dict[str, TemplateInfo] = {}
        for logical_id, e in manifest["templates"].items():
            if e["language"] not in ("shared", language):
                continue
            self._infos[logical_id] = TemplateInfo(
                logical_id=logical_id,
                language=e["language"],
                category=e["category"],
                file=self.root / e["file"],
                threshold=float(e["threshold"]),
                roi=tuple(e["roi"]),
            )
        self._loaded: dict[str, Template] = {}

    def ids(self, category: str | None = None) -> list[str]:
        return [i for i, info in self._infos.items() if category is None or info.category == category]

    def has(self, logical_id: str) -> bool:
        return logical_id in self._infos

    def info(self, logical_id: str) -> TemplateInfo:
        return self._infos[logical_id]

    def get(self, logical_id: str) -> Template:
        t = self._loaded.get(logical_id)
        if t is None:
            info = self._infos[logical_id]
            img = read_image(info.file)
            if img is None:
                raise FileNotFoundError(info.file)
            t = Template(info, img)
            self._loaded[logical_id] = t
        return t


def iou(a: Rect, b: Rect) -> float:
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    ix = max(0, min(ax0 + aw, bx0 + bw) - max(ax0, bx0))
    iy = max(0, min(ay0 + ah, by0 + bh) - max(ay0, by0))
    inter = ix * iy
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


def nms(matches: Sequence[Match], iou_threshold: float = 0.3) -> list[Match]:
    """依分數由高到低，丟掉與已保留者重疊 IoU 超過門檻的框。"""
    kept: list[Match] = []
    for m in sorted(matches, key=lambda m: m.score, reverse=True):
        if all(iou(m.box, k.box) <= iou_threshold for k in kept):
            kept.append(m)
    return kept


def color_similarity(patch_bgr: np.ndarray, tmpl_mean_bgr: np.ndarray) -> float:
    """平均色距離換算 0..1（1＝同色）。只用來擋『形狀像、顏色全錯』的誤判。"""
    mean = patch_bgr.reshape(-1, 3).mean(axis=0)
    return float(max(0.0, 1.0 - np.abs(mean - tmpl_mean_bgr).mean() / 128.0))


def match_gray(
    image_gray: np.ndarray,
    tmpl_gray: np.ndarray,
    threshold: float,
    roi: Rect = FULL_ROI,
    scale: float = 1.0,
    max_candidates: int = MAX_RAW_CANDIDATES,
) -> list[tuple[Rect, float]]:
    """單一尺度的 TM_CCOEFF_NORMED。回傳 [(box, score)]，box 為整張影像座標，未做 NMS。"""
    if scale != 1.0:
        tw = max(1, round(tmpl_gray.shape[1] * scale))
        th = max(1, round(tmpl_gray.shape[0] * scale))
        tmpl_gray = cv2.resize(tmpl_gray, (tw, th), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
    th, tw = tmpl_gray.shape[:2]
    ih, iw = image_gray.shape[:2]
    x, y, w, h = roi
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(iw, x + w), min(ih, y + h)
    if x1 - x0 < tw or y1 - y0 < th:
        return []
    if float(tmpl_gray.std()) < 1e-3:  # 全平坦範本，相關係數無意義
        return []
    region = image_gray[y0:y1, x0:x1]
    res = cv2.matchTemplate(region, tmpl_gray, cv2.TM_CCOEFF_NORMED)
    res = np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)
    ys, xs = np.where(res >= threshold)
    if len(xs) == 0:
        return []
    scores = res[ys, xs]
    if len(xs) > max_candidates:
        top = np.argpartition(-scores, max_candidates)[:max_candidates]
        xs, ys, scores = xs[top], ys[top], scores[top]
    return [((int(px) + x0, int(py) + y0, tw, th), float(s)) for px, py, s in zip(xs, ys, scores)]


class TemplateMatcher:
    """對 FrameContext 做範本搜尋：灰階 TM_CCOEFF_NORMED＋ROI＋NMS＋可選多尺度／彩色驗證。
    結果依參數記在 ctx（同幀快取）。"""

    def __init__(self, library: TemplateLibrary, nms_iou: float = 0.3) -> None:
        self.library = library
        self.nms_iou = nms_iou

    def find(
        self,
        ctx: FrameContext,
        logical_id: str,
        *,
        threshold: float | None = None,
        roi: Rect | None = None,
        scales: Sequence[float] = (1.0,),
        color_check: bool = False,
        color_min: float = COLOR_MIN_DEFAULT,
    ) -> list[Match]:
        """回傳通過門檻的候選（分數高到低）。scales 預設 (1.0,)；需要時可給如 (0.97, 1.0, 1.03)。"""
        tmpl = self.library.get(logical_id)
        thr = tmpl.info.threshold if threshold is None else threshold
        search = tuple(roi) if roi is not None else tmpl.info.roi
        key = ("tm", logical_id, thr, search, tuple(scales), color_check, color_min)
        return ctx.memo(key, lambda: self._find(ctx, tmpl, thr, search, tuple(scales), color_check, color_min))

    def best(self, ctx: FrameContext, logical_id: str, **kw) -> Match | None:
        found = self.find(ctx, logical_id, **kw)
        return found[0] if found else None

    def _find(self, ctx, tmpl: Template, thr, roi, scales, color_check, color_min) -> list[Match]:
        raw: list[Match] = []
        for s in scales:
            for box, score in match_gray(ctx.gray, tmpl.gray, thr, roi, s):
                raw.append(Match(tmpl.info.logical_id, box, score, s))
        out: list[Match] = []
        for m in nms(raw, self.nms_iou):
            if color_check:
                x, y, w, h = m.box
                cs = color_similarity(ctx.base[y:y + h, x:x + w], tmpl.mean_bgr)
                if cs < color_min:
                    continue
                m = Match(m.logical_id, m.box, m.score, m.scale, cs)
            out.append(m)
        return out
