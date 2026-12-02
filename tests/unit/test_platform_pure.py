import cv2
import numpy as np

from limbus_auto.diagnostics.replay import DirectoryCapture, VirtualClock
from limbus_auto.platform.windows.capture import validate_image
from limbus_auto.platform.windows.hotkeys import is_injected_key, is_injected_mouse
from limbus_auto.platform.windows.input import SCAN_CODES, normalize_abs


def test_black_or_uniform_frame_is_rejected():
    assert validate_image(np.zeros((4, 4, 3), np.uint8)) == "uniform_frame"
    assert validate_image(np.full((4, 4, 3), 9, np.uint8)) == "uniform_frame"
    assert validate_image(None) == "empty"


def test_normal_frame_is_accepted():
    img = np.zeros((4, 4, 3), np.uint8)
    img[0, 0] = 255
    assert validate_image(img) == ""


def test_scan_codes_for_p_and_enter():
    assert SCAN_CODES == {"p": 0x19, "enter": 0x1C}


def test_normalize_abs_corners_and_negative_origin():
    assert normalize_abs((0, 0), 0, 0, 1920, 1080) == (0, 0)
    assert normalize_abs((1919, 1079), 0, 0, 1920, 1080) == (65535, 65535)
    assert normalize_abs((-1920, 0), -1920, 0, 3840, 1080) == (0, 0)


def test_injected_flags_are_detected():
    assert is_injected_mouse(0x01) and not is_injected_mouse(0)
    assert is_injected_key(0x10) and not is_injected_key(0)


def test_directory_capture_feeds_in_order_then_exhausts(tmp_path):
    for i in (2, 1):
        cv2.imwrite(str(tmp_path / f"{i}.png"), np.full((4, 4, 3), i * 10, np.uint8))
    cap = DirectoryCapture(tmp_path)
    assert cap.capture().image[0, 0, 0] == 10
    assert cap.capture().image[0, 0, 0] == 20
    assert cap.capture().error == "exhausted"


def test_virtual_clock_advances_without_sleeping():
    c = VirtualClock(1.0)
    c.sleep(2.5)
    assert c() == 3.5
