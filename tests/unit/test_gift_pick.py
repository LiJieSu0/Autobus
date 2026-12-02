import cv2
from limbus_auto.imaging.imageio import read_image
import numpy as np
import pytest

from limbus_auto.workflows.gift_pick import CATALOG, gift_score, identify_gift, load_gifts, pick_gift

W = {"charge": 3, "tremor": 2, "bleed": 1, "other": 0}


def icon(gid, scale=1.0):
    img = read_image(CATALOG / "icons" / "gifts" / f"{gid}.png", cv2.IMREAD_UNCHANGED)
    if img.shape[2] == 4:
        a = img[:, :, 3:4] / 255.0
        img = (img[:, :, :3] * a).astype(np.uint8)
    return cv2.resize(img, None, fx=scale, fy=scale)


def gift_with(keyword):
    return next(g["id"] for g in load_gifts().values() if g["keyword"] == keyword
                and (CATALOG / "icons" / "gifts" / f"{g['id']}.png").exists())


def test_identify_recovers_icon_at_a_different_scale():
    gid = gift_with("charge")
    found, score = identify_gift(icon(gid, 0.6))
    assert found == gid and score > 0.9


def test_noise_is_not_recognised():
    rng = np.random.default_rng(1)
    assert identify_gift(rng.integers(0, 255, (60, 60, 3), dtype=np.uint8))[0] is None


def test_pick_prefers_higher_keyword_weight():
    crops = [icon(gift_with("bleed")), icon(gift_with("charge")), icon(gift_with("tremor"))]
    c = pick_gift(crops, W)
    assert c.index == 1 and c.score == 3


def test_pick_falls_back_to_first_when_nothing_recognised():
    rng = np.random.default_rng(2)
    crops = [rng.integers(0, 255, (60, 60, 3), dtype=np.uint8) for _ in range(3)]
    c = pick_gift(crops, W)
    assert c.index == 0 and c.reason.startswith("fallback")


def test_ties_take_the_leftmost():
    a, b = gift_with("other"), gift_with("other")
    assert pick_gift([icon(a), icon(b)], W).index == 0


def test_unknown_id_scores_minus_one_and_empty_crops_raise():
    assert gift_score("no_such_gift", W) == -1
    with pytest.raises(ValueError):
        pick_gift([], W)
