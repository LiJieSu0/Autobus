from __future__ import annotations

from typing import Any, Callable

import cv2
import numpy as np

from limbus_auto.imaging.frame import Frame


class FrameContext:
    """單一幀的辨識工作區：base／灰階只算一次，辨識結果依鍵記憶（同幀快取）。
    快取生命週期＝這個物件；新幀請建新的 FrameContext，絕不跨幀沿用。"""

    def __init__(self, frame: Frame) -> None:
        self.frame = frame
        self._base: np.ndarray | None = None
        self._gray: np.ndarray | None = None
        self._memo: dict[Any, Any] = {}
        self.stats = {"hits": 0, "misses": 0}

    @property
    def base(self) -> np.ndarray:
        if self._base is None:
            self._base = self.frame.base
        return self._base

    @property
    def gray(self) -> np.ndarray:
        if self._gray is None:
            self._gray = cv2.cvtColor(self.base, cv2.COLOR_BGR2GRAY)
        return self._gray

    def memo(self, key: Any, compute: Callable[[], Any]) -> Any:
        if key in self._memo:
            self.stats["hits"] += 1
            return self._memo[key]
        self.stats["misses"] += 1
        value = compute()
        self._memo[key] = value
        return value
