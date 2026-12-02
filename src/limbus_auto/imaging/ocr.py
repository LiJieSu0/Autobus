from __future__ import annotations

import math
from dataclasses import dataclass

import cv2
import numpy as np

from limbus_auto.imaging.context import FrameContext
from limbus_auto.imaging.templates import Rect

MIN_OCR_HEIGHT = 40  # 原圖 ROI 高度低於此值就放大（小字辨識較準）
MAX_UPSCALE = 4.0


@dataclass(frozen=True)
class OcrLine:
    text: str
    box: Rect  # base 座標 x,y,w,h
    score: float


def raw_crop_origin(frame, base_rect: Rect) -> tuple[int, int]:
    """base_rect 左上角對應到原圖的整數起點；與 Frame.raw_roi 的夾限方式一致。"""
    x, y, _, _ = base_rect
    cx, cy = frame.to_client((x, y))
    rh, rw = frame.raw.shape[:2]
    return min(max(int(math.floor(cx)), 0), rw), min(max(int(math.floor(cy)), 0), rh)


def to_base_box(frame, origin: tuple[int, int], pts: list[list[float]], upscale: float) -> Rect:
    """OCR 在放大後的原圖 ROI 中的四點框 → base 座標 (x,y,w,h)。"""
    arr = np.asarray(pts, dtype=float)
    ox, oy = origin
    x0 = ox + arr[:, 0].min() / upscale
    x1 = ox + arr[:, 0].max() / upscale
    y0 = oy + arr[:, 1].min() / upscale
    y1 = oy + arr[:, 1].max() / upscale
    bx0, by0 = frame.to_base((x0, y0))
    bx1, by1 = frame.to_base((x1, y1))
    return int(round(bx0)), int(round(by0)), int(round(bx1 - bx0)), int(round(by1 - by0))


class OcrEngine:
    """區域 OCR（RapidOCR / onnxruntime，英文為主）。用原圖 ROI 辨識，框再轉回 base 座標；同幀快取。
    引擎延遲建立（第一次呼叫才載入模型）。"""

    def __init__(self, engine=None) -> None:
        self._engine = engine

    def _get_engine(self):
        if self._engine is None:
            from rapidocr_onnxruntime import RapidOCR

            self._engine = RapidOCR()
        return self._engine

    def read(self, ctx: FrameContext, base_rect: Rect, min_score: float = 0.5) -> list[OcrLine]:
        key = ("ocr", tuple(base_rect), min_score)
        return ctx.memo(key, lambda: self._read(ctx, base_rect, min_score))

    def text(self, ctx: FrameContext, base_rect: Rect, min_score: float = 0.5) -> str:
        """ROI 內所有文字行（由上而下、由左而右）以空白串接。"""
        lines = sorted(self.read(ctx, base_rect, min_score), key=lambda l: (l.box[1] // 12, l.box[0]))
        return " ".join(l.text for l in lines)

    def _read(self, ctx: FrameContext, base_rect: Rect, min_score: float) -> list[OcrLine]:
        frame = ctx.frame
        crop = frame.raw_roi(base_rect)
        if crop.size == 0:
            return []
        origin = raw_crop_origin(frame, base_rect)
        upscale = 1.0
        if crop.shape[0] < MIN_OCR_HEIGHT:
            upscale = min(MAX_UPSCALE, MIN_OCR_HEIGHT / crop.shape[0])
            crop = cv2.resize(crop, None, fx=upscale, fy=upscale, interpolation=cv2.INTER_CUBIC)
        result, _ = self._get_engine()(np.ascontiguousarray(crop))
        lines: list[OcrLine] = []
        for pts, text, score in result or []:
            score = float(score)
            if score < min_score or not str(text).strip():
                continue
            lines.append(OcrLine(str(text).strip(), to_base_box(frame, origin, pts, upscale), score))
        return lines
