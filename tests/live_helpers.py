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
