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
class WindowSnapshot:
    """某一時刻的視窗身分與幾何。generation 在視窗重新綁定（換 HWND／重啟）時遞增；
    version 在幾何或綁定變化時單調遞增。"""

    hwnd: int
    generation: int
    geometry: ClientGeometry
    version: int


@dataclass(frozen=True)
class Frame:
    frame_id: int
    timestamp: float  # 單調時間
    snapshot: WindowSnapshot  # 截圖當下（前後核對一致）的視窗快照
    raw: np.ndarray  # BGR，客戶區原圖（唯讀）

    def __post_init__(self):
        g = self.snapshot.geometry
        if self.raw.ndim != 3 or self.raw.shape[:2] != (g.height, g.width):
            raise ValueError(
                f"raw shape {self.raw.shape} does not match client geometry {g.width}x{g.height}"
            )
        self.raw.setflags(write=False)

    @property
    def hwnd(self) -> int:
        return self.snapshot.hwnd

    @property
    def geometry(self) -> ClientGeometry:
        return self.snapshot.geometry

    @property
    def geometry_version(self) -> int:
        return self.snapshot.version

    @property
    def generation(self) -> int:
        return self.snapshot.generation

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
        g = self.geometry
        return pt[0] * BASE_W / g.width, pt[1] * BASE_H / g.height

    def to_client(self, pt: tuple[float, float]) -> tuple[float, float]:
        """base 座標 -> 客戶區像素座標。"""
        g = self.geometry
        return pt[0] * g.width / BASE_W, pt[1] * g.height / BASE_H

    def to_screen(self, pt: tuple[float, float]) -> tuple[int, int]:
        """base 座標 -> 螢幕座標。"""
        cx, cy = self.to_client(pt)
        return round(self.geometry.left + cx), round(self.geometry.top + cy)

    def raw_roi(self, base_rect: tuple[int, int, int, int]) -> np.ndarray:
        """base 座標 (x,y,w,h) 對應的原圖區塊（給 OCR 用原解析度）。超出範圍者夾限；全在外則為空。"""
        x, y, w, h = base_rect
        x0, y0 = self.to_client((x, y))
        x1, y1 = self.to_client((x + w, y + h))
        rh, rw = self.raw.shape[:2]
        ix0 = min(max(int(np.floor(x0)), 0), rw)
        iy0 = min(max(int(np.floor(y0)), 0), rh)
        ix1 = min(max(int(np.ceil(x1)), 0), rw)
        iy1 = min(max(int(np.ceil(y1)), 0), rh)
        if ix1 <= ix0 or iy1 <= iy0:
            return self.raw[0:0, 0:0]
        return self.raw[iy0:iy1, ix0:ix1]
