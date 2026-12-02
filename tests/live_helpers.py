"""用 live fixture 影像組出真實 View（真辨識器，不經截圖／控制器）。"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from limbus_auto.imaging.context import FrameContext
from limbus_auto.imaging.frame_source import frame_from_image
from limbus_auto.imaging.imageio import read_image
from limbus_auto.perception.factory import build_recognizer
from limbus_auto.perception.sensor import SceneSensor
from limbus_auto.perception.view import View

LIVE = Path(__file__).resolve().parent / "fixtures" / "screens" / "live"


@lru_cache(maxsize=1)
def _sensor() -> SceneSensor:
    return SceneSensor(build_recognizer("en", with_ocr=False))


def live_view(name: str) -> View:
    frame = frame_from_image(read_image(LIVE / name))
    ctx = FrameContext(frame)
    sensor = _sensor()
    return View(frame, sensor.observe(ctx), ctx, sensor)


class _OcrStub:
    """真辨識器 + 罐頭 OCR（依 ROI 回傳預設的行；沒登錄的 ROI 回空）。"""

    def __init__(self, real, canned):
        self._real, self._canned = real, canned

    def observe(self, ctx):
        return self._real.observe(ctx)

    def find(self, ctx, anchor_id):
        return self._real.find(ctx, anchor_id)

    def find_all(self, ctx, anchor_id, **kw):
        return self._real.find_all(ctx, anchor_id, **kw)

    def ocr_read(self, ctx, rect, min_score=0.4):
        from limbus_auto.imaging.ocr import OcrLine

        return [OcrLine(t, tuple(b), 0.95) for t, b in self._canned.get(tuple(rect), [])]


def live_view_ocr(name: str, canned: dict) -> View:
    """live fixture 影像 + 罐頭 OCR：canned = {roi: [(text, (x,y,w,h)), ...]}。"""
    frame = frame_from_image(read_image(LIVE / name))
    ctx = FrameContext(frame)
    sensor = _OcrStub(_sensor(), canned)
    return View(frame, sensor.observe(ctx), ctx, sensor)
