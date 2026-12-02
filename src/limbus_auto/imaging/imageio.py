from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np


def read_image(path: Path | str, flags: int = cv2.IMREAD_COLOR) -> np.ndarray | None:
    """cv2.imread 在 Windows 不支援非 ASCII 路徑（本機 repo 路徑含中文），改走 imdecode。失敗回 None。"""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
    except OSError:
        return None
    if data.size == 0:
        return None
    return cv2.imdecode(data, flags)


def write_image(path: Path | str, image: np.ndarray) -> bool:
    """cv2.imwrite 的非 ASCII 路徑安全版（副檔名決定編碼格式）。"""
    p = Path(path)
    ok, buf = cv2.imencode(p.suffix or ".png", image)
    if not ok:
        return False
    buf.tofile(str(p))
    return True
