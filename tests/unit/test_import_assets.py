import importlib.util
from pathlib import Path

import numpy as np

_spec = importlib.util.spec_from_file_location(
    "import_aalc_assets", Path(__file__).resolve().parents[2] / "tools" / "import_aalc_assets.py"
)
mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mod)


def masked_screen(x, y, w, h):
    img = np.zeros((1440, 2560, 3), np.uint8)
    img[y:y + h, x:x + w] = 200
    return img


def test_mask_bbox_found_for_blackout_screen():
    assert mod.find_mask_bbox(masked_screen(400, 300, 120, 80)) == (400, 300, 120, 80)


def test_small_crop_is_not_treated_as_masked():
    assert mod.find_mask_bbox(np.full((60, 80, 3), 200, np.uint8)) is None


def test_real_fullscreen_screenshot_is_not_treated_as_masked():
    assert mod.find_mask_bbox(np.full((1440, 2560, 3), 90, np.uint8)) is None


def test_import_asset_crops_to_bbox_and_scales_075():
    tmpl, roi, size, masked = mod.import_asset(masked_screen(400, 300, 120, 80))
    assert masked and size == [120, 80]
    assert tmpl.shape[:2] == (60, 90)
    assert roi[0] == int(400 * 0.75 - mod.ROI_PAD) and roi[1] == int(300 * 0.75 - mod.ROI_PAD)


def test_roi_is_clamped_to_base_frame():
    roi = mod.suggest_roi((2500, 1400, 60, 40))
    assert roi[0] + roi[2] <= 1920 and roi[1] + roi[3] <= 1080


def test_unmasked_asset_searches_whole_screen():
    _, roi, _, masked = mod.import_asset(np.full((60, 80, 3), 200, np.uint8))
    assert not masked and roi == [0, 0, 1920, 1080]
