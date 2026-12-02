import cv2
import numpy as np
import pytest

from limbus_auto.imaging.context import FrameContext
from limbus_auto.imaging.frame import ClientGeometry, Frame, WindowSnapshot
from limbus_auto.imaging.ocr import OcrEngine, raw_crop_origin, to_base_box

BOX = [[0, 0], [10, 0], [10, 10], [0, 10]]


def text_frame(w, h, text, base_xy, base_scale=2.0):
    """在 w×h 客戶區畫白字；base_xy 為文字左下角（base 座標）。"""
    raw = np.zeros((h, w, 3), np.uint8)
    sx = w / 1920
    cv2.putText(raw, text, (int(base_xy[0] * sx), int(base_xy[1] * sx)), cv2.FONT_HERSHEY_SIMPLEX,
                base_scale * sx, (255, 255, 255), max(2, int(3 * sx)), cv2.LINE_AA)
    snap = WindowSnapshot(1, 1, ClientGeometry(0, 0, w, h), 1)
    return Frame(1, 0.0, snap, raw)


def test_to_base_box_converts_crop_pixels_back_to_base_coordinates():
    f = text_frame(2286, 1286, "x", (10, 10))
    scale = 2286 / 1920
    origin = (int(500 * scale), int(300 * scale))
    pts = [[0, 0], [100, 0], [100, 20], [0, 20]]
    x, y, w, h = to_base_box(f, origin, pts, upscale=1.0)
    assert abs(x - 500) <= 1 and abs(y - 300) <= 1
    assert abs(w - 100 / scale) <= 1 and abs(h - 20 / scale) <= 1


def test_to_base_box_accounts_for_upscale():
    f = text_frame(1920, 1080, "x", (10, 10))
    assert to_base_box(f, (100, 100), [[0, 0], [80, 0], [80, 40], [0, 40]], upscale=2.0) == (100, 100, 40, 20)


def test_raw_crop_origin_clamps_negative_start_to_zero():
    f = text_frame(1920, 1080, "x", (10, 10))
    assert raw_crop_origin(f, (-50, -50, 100, 100)) == (0, 0)


def test_region_outside_frame_returns_no_lines():
    f = text_frame(1920, 1080, "x", (10, 10))
    assert OcrEngine(engine=lambda img: (None, None)).read(FrameContext(f), (5000, 5000, 100, 100)) == []


def test_low_score_and_blank_lines_are_filtered():
    f = text_frame(1920, 1080, "x", (10, 10))
    fake = lambda img: ([(BOX, "good", 0.9), (BOX, "bad", 0.2), (BOX, "  ", 0.9)], None)
    lines = OcrEngine(engine=fake).read(FrameContext(f), (0, 0, 400, 100))
    assert [l.text for l in lines] == ["good"]


def test_same_frame_cache_runs_engine_once():
    f = text_frame(1920, 1080, "x", (10, 10))
    calls = []

    def fake(img):
        calls.append(1)
        return None, None

    eng = OcrEngine(engine=fake)
    ctx = FrameContext(f)
    eng.read(ctx, (0, 0, 400, 100))
    eng.read(ctx, (0, 0, 400, 100))
    assert len(calls) == 1


@pytest.mark.slow
@pytest.mark.parametrize("size", [(1920, 1080), (2286, 1286)])
def test_rapidocr_reads_english_text_and_returns_base_box(size):
    f = text_frame(*size, "Mirror Dungeons", (300, 400))
    lines = OcrEngine().read(FrameContext(f), (200, 300, 900, 200))
    joined = " ".join(l.text for l in lines).lower().replace(" ", "")
    assert "mirror" in joined and "dungeon" in joined
    x, y, w, h = lines[0].box
    assert 250 <= x <= 400 and 300 <= y <= 450
