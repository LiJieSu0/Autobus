import json

import cv2
import numpy as np

from limbus_auto.imaging.context import FrameContext
from limbus_auto.imaging.frame_source import frame_from_image
from limbus_auto.imaging.templates import (
    Match,
    TemplateLibrary,
    TemplateMatcher,
    iou,
    match_gray,
    nms,
)
from tests.helpers import canvas, make_library, pattern


def ctx_of(image):
    return FrameContext(frame_from_image(image))


def test_finds_template_at_known_position(tmp_path):
    t = pattern()
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {})}))
    got = m.best(ctx_of(canvas((t, (700, 400)))), "a.t")
    assert got is not None
    assert got.box == (700, 400, 40, 30)
    assert got.score > 0.99


def test_returns_nothing_when_template_absent(tmp_path):
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (pattern(), {})}))
    assert m.find(ctx_of(canvas()), "a.t") == []


def test_roi_excludes_matches_outside_search_region(tmp_path):
    t = pattern()
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {"roi": [0, 0, 300, 300]})}))
    assert m.find(ctx_of(canvas((t, (700, 400)))), "a.t") == []
    assert m.find(ctx_of(canvas((t, (100, 100)))), "a.t")


def test_roi_override_beats_manifest_roi(tmp_path):
    t = pattern()
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {"roi": [0, 0, 300, 300]})}))
    assert m.find(ctx_of(canvas((t, (700, 400)))), "a.t", roi=(600, 300, 300, 300))


def test_multiple_instances_are_all_returned_after_nms(tmp_path):
    t = pattern()
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {})}))
    found = m.find(ctx_of(canvas((t, (200, 200)), (t, (900, 600)))), "a.t")
    assert sorted(f.box[:2] for f in found) == [(200, 200), (900, 600)]


def test_threshold_override_can_reject_weak_match(tmp_path):
    t = pattern()
    noisy = t.astype(np.int16) + np.random.default_rng(3).integers(-60, 60, t.shape)
    noisy = np.clip(noisy, 0, 255).astype(np.uint8)
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {})}))
    img = canvas((noisy, (500, 500)))
    assert m.find(ctx_of(img), "a.t", threshold=0.99) == []
    assert m.find(ctx_of(img), "a.t", threshold=0.5)


def test_flat_template_never_matches(tmp_path):
    flat = np.full((30, 40, 3), 128, np.uint8)
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (flat, {"threshold": 0.1})}))
    assert m.find(ctx_of(canvas((flat, (100, 100)))), "a.t") == []


def test_template_larger_than_roi_returns_empty(tmp_path):
    t = pattern()
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {})}))
    assert m.find(ctx_of(canvas((t, (10, 10)))), "a.t", roi=(0, 0, 20, 20)) == []


def test_multiscale_finds_slightly_larger_instance(tmp_path):
    t = pattern(80, 60)
    big = cv2.resize(t, (84, 63), interpolation=cv2.INTER_LINEAR)  # 約 1.05 倍
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {})}))
    img = canvas((big, (600, 300)))
    single = m.best(ctx_of(img), "a.t", threshold=0.9)
    multi = m.best(ctx_of(img), "a.t", threshold=0.9, scales=(1.0, 1.05))
    assert multi is not None
    assert multi.scale == 1.05
    assert single is None or single.score < multi.score


def test_color_check_rejects_same_shape_wrong_color(tmp_path):
    t = pattern(color=(200, 60, 60))
    wrong = pattern(color=(60, 60, 200))
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {})}))
    img = canvas((wrong, (500, 500)))
    assert m.best(ctx_of(img), "a.t") is not None  # 灰階形狀相同
    assert m.best(ctx_of(img), "a.t", color_check=True) is None


def test_color_check_accepts_right_color_and_reports_score(tmp_path):
    t = pattern()
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {})}))
    got = m.best(ctx_of(canvas((t, (500, 500)))), "a.t", color_check=True)
    assert got is not None and got.color_score > 0.95


def test_same_frame_cache_reuses_result(tmp_path):
    t = pattern()
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {})}))
    ctx = ctx_of(canvas((t, (500, 500))))
    first = m.find(ctx, "a.t")
    misses = ctx.stats["misses"]
    second = m.find(ctx, "a.t")
    assert second is first
    assert ctx.stats["misses"] == misses


def test_cache_is_not_shared_across_frames(tmp_path):
    t = pattern()
    m = TemplateMatcher(make_library(tmp_path, {"a.t": (t, {})}))
    assert m.find(ctx_of(canvas((t, (500, 500)))), "a.t")
    assert m.find(ctx_of(canvas()), "a.t") == []


def test_nms_keeps_highest_scoring_of_overlapping_boxes():
    a = Match("x", (100, 100, 40, 30), 0.9)
    b = Match("x", (103, 101, 40, 30), 0.95)
    c = Match("x", (400, 400, 40, 30), 0.85)
    kept = nms([a, b, c])
    assert [k.box for k in kept] == [b.box, c.box]


def test_iou_of_disjoint_boxes_is_zero():
    assert iou((0, 0, 10, 10), (50, 50, 10, 10)) == 0.0


def test_match_gray_clamps_roi_to_image_bounds():
    img = np.zeros((100, 100), np.uint8)
    tmpl = pattern(10, 10)[:, :, 0]
    img[80:90, 80:90] = tmpl
    found = match_gray(img, tmpl, 0.9, roi=(50, 50, 500, 500))
    assert found and found[0][0][:2] == (80, 80)


def test_library_filters_other_language(tmp_path):
    entries = {
        "a.t": {"language": "en", "category": "a", "file": "x.png", "threshold": 0.8, "roi": [0, 0, 1, 1]},
        "b.t": {"language": "zh-TW", "category": "b", "file": "y.png", "threshold": 0.8, "roi": [0, 0, 1, 1]},
        "c.t": {"language": "shared", "category": "c", "file": "z.png", "threshold": 0.8, "roi": [0, 0, 1, 1]},
    }
    (tmp_path / "manifest.json").write_text(json.dumps({"templates": entries}), encoding="utf-8")
    lib = TemplateLibrary(tmp_path, "en")
    assert lib.has("a.t") and lib.has("c.t") and not lib.has("b.t")
