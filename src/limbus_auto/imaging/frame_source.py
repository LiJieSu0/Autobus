from __future__ import annotations

import numpy as np

from limbus_auto.imaging.frame import ClientGeometry, Frame, WindowSnapshot


def frame_from_image(image: np.ndarray, frame_id: int = 0, timestamp: float = 0.0) -> Frame:
    """離線影像（測試、回放、fixture）包成 Frame：客戶區＝影像尺寸，視窗身分為假值。"""
    h, w = image.shape[:2]
    snap = WindowSnapshot(hwnd=0, generation=0, geometry=ClientGeometry(0, 0, w, h), version=0)
    return Frame(frame_id, timestamp, snap, image.copy())
