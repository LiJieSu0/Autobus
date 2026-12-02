import cv2
import numpy as np
import pytest

from limbus_auto.imaging.frame import ClientGeometry, Frame, WindowSnapshot


def make(w, h, left=100, top=50):
    raw = np.random.default_rng(0).integers(0, 255, (h, w, 3), dtype=np.uint8)
    return Frame(1, 0.0, WindowSnapshot(1, 1, ClientGeometry(left, top, w, h), 1), raw)


@pytest.mark.parametrize("size", [(1280, 720), (2286, 1252), (2560, 1440), (1920, 1080), (1333, 750)])
def test_base_image_is_1920x1080(size):
    f = make(*size)
    assert f.base.shape == (1080, 1920, 3)


@pytest.mark.parametrize("size", [(1280, 720), (2286, 1252), (1333, 750)])
def test_to_base_to_client_roundtrip_within_one_pixel(size):
    f = make(*size)
    for pt in [(0, 0), (123.4, 77.7), (size[0] - 1, size[1] - 1)]:
        back = f.to_client(f.to_base(pt))
        assert abs(back[0] - pt[0]) <= 1 and abs(back[1] - pt[1]) <= 1


def test_to_screen_applies_client_origin_and_scale():
    f = make(1280, 720, left=100, top=50)
    assert f.to_screen((960, 540)) == (100 + 640, 50 + 360)


def test_base_screen_roundtrip_non_integer_scale():
    f = make(1333, 750, left=7, top=9)
    sx, sy = f.to_screen((1000, 500))
    bx, by = f.to_base((sx - 7, sy - 9))
    assert abs(bx - 1000) <= 1.5 and abs(by - 500) <= 1.5


def test_raw_roi_uses_original_resolution():
    f = make(2560, 1440)
    roi = f.raw_roi((0, 0, 960, 540))
    assert roi.shape[:2] == (720, 1280)


def test_raw_roi_clamps_to_image_bounds():
    f = make(1280, 720)
    roi = f.raw_roi((1800, 1000, 500, 500))
    assert roi.shape[0] > 0 and roi.shape[1] > 0
    assert roi.shape[1] <= 1280 and roi.shape[0] <= 720


def test_raw_is_read_only():
    f = make(1280, 720)
    with pytest.raises(ValueError):
        f.raw[0, 0, 0] = 1


def test_upscale_uses_cubic_and_downscale_area():
    small, big = make(1280, 720), make(2560, 1440)
    assert np.array_equal(small.base, cv2.resize(small.raw, (1920, 1080), interpolation=cv2.INTER_CUBIC))
    assert np.array_equal(big.base, cv2.resize(big.raw, (1920, 1080), interpolation=cv2.INTER_AREA))


def test_raw_roi_entirely_left_or_above_is_empty():
    f = make(1920, 1080)
    assert f.raw_roi((-100, 0, 50, 50)).size == 0
    assert f.raw_roi((0, -100, 50, 50)).size == 0


def test_raw_roi_partially_outside_is_clamped():
    f = make(1920, 1080)
    assert f.raw_roi((-50, -50, 100, 100)).shape[:2] == (50, 50)


def test_raw_roi_entirely_right_or_below_is_empty():
    f = make(1920, 1080)
    assert f.raw_roi((2000, 0, 50, 50)).size == 0


def test_frame_rejects_raw_shape_not_matching_geometry():
    raw = np.zeros((100, 100, 3), np.uint8)
    with pytest.raises(ValueError):
        Frame(1, 0.0, WindowSnapshot(1, 1, ClientGeometry(0, 0, 200, 100), 1), raw)


def test_frame_exposes_snapshot_fields():
    f = make(1280, 720)
    assert (f.hwnd, f.generation, f.geometry_version) == (1, 1, 1)
