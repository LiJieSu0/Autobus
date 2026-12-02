from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

BASE_W = 1920
BASE_H = 1080


@dataclass(frozen=True)
class ClientGeometry:
    """客戶區幾何（螢幕座標、像素）。"""

    left: int
    top: int
    width: int
    height: int
    dpi: int = 96


@dataclass(frozen=True)
class Frame:
    frame_id: int
    timestamp: float  # 單調時間
    hwnd: int
    geometry: ClientGeometry
    geometry_version: int
    raw: np.ndarray  # BGR，客戶區原圖（唯讀）

    def __post_init__(self):
        self.raw.setflags(write=False)

    @property
    def scale_x(self) -> float:
        return self.geometry.width / BASE_W

    @property
    def scale_y(self) -> float:
        return self.geometry.height / BASE_H

    @property
    def base(self) -> np.ndarray:
        """1920x1080 基準影像；縮小 INTER_AREA、放大 INTER_CUBIC。"""
        h, w = self.raw.shape[:2]
        if (w, h) == (BASE_W, BASE_H):
            return self.raw
        interp = cv2.INTER_AREA if w * h > BASE_W * BASE_H else cv2.INTER_CUBIC
        out = cv2.resize(self.raw, (BASE_W, BASE_H), interpolation=interp)
        out.setflags(write=False)
        return out

    def to_base(self, pt: tuple[float, float]) -> tuple[float, float]:
        """客戶區像素座標 -> base 座標。"""
        return pt[0] * BASE_W / self.geometry.width, pt[1] * BASE_H / self.geometry.height

    def to_client(self, pt: tuple[float, float]) -> tuple[float, float]:
        """base 座標 -> 客戶區像素座標。"""
        return pt[0] * self.geometry.width / BASE_W, pt[1] * self.geometry.height / BASE_H

    def to_screen(self, pt: tuple[float, float]) -> tuple[int, int]:
        """base 座標 -> 螢幕座標。"""
        cx, cy = self.to_client(pt)
        return round(self.geometry.left + cx), round(self.geometry.top + cy)

    def raw_roi(self, base_rect: tuple[int, int, int, int]) -> np.ndarray:
        """base 座標 (x,y,w,h) 對應的原圖區塊（給 OCR 用原解析度）。"""
        x, y, w, h = base_rect
        x0, y0 = self.to_client((x, y))
        x1, y1 = self.to_client((x + w, y + h))
        rh, rw = self.raw.shape[:2]
        ix0, iy0 = max(0, int(np.floor(x0))), max(0, int(np.floor(y0)))
        ix1, iy1 = min(rw, int(np.ceil(x1))), min(rh, int(np.ceil(y1)))
        return self.raw[iy0:iy1, ix0:ix1]
