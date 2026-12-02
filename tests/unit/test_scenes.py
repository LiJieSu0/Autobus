import json
from pathlib import Path

import pytest

from limbus_auto.imaging.frame_source import frame_from_image
from limbus_auto.imaging.imageio import read_image
from limbus_auto.imaging.templates import TemplateMatcher
from limbus_auto.perception.factory import SCENES_TOML, build_recognizer
from limbus_auto.perception.scenes import (
    UNKNOWN,
    Anchor,
    OcrRule,
    SceneDef,
    SceneRecognizer,
    load_scene_defs,
)
from tests.helpers import canvas, make_library, pattern

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "screens"


def recognizer(tmp_path, defs):
    tmpls = {f"s.{n}": (pattern(seed=i + 1), {}) for i, n in enumerate("abcd")}
    lib = make_library(tmp_path, tmpls)
    return SceneRecognizer(TemplateMatcher(lib), tuple(defs)), tmpls


def frame_with(tmpls, **placed):
    return frame_from_image(canvas(*[(tmpls[f"s.{k}"][0], pos) for k, pos in placed.items()]))


def test_unknown_when_nothing_matches(tmp_path):
    rec, t = recognizer(tmp_path, [SceneDef("page", 50, anchors=(Anchor("s.a"),))])
    obs = rec.observe(frame_with(t))
    assert obs.scene == UNKNOWN and obs.candidates == ()


def test_scene_matches_with_single_anchor(tmp_path):
    rec, t = recognizer(tmp_path, [SceneDef("page", 50, anchors=(Anchor("s.a"),))])
    obs = rec.observe(frame_with(t, a=(300, 300)))
    assert obs.scene == "page"
    assert obs.evidence["hits"]["page"][0]["box"][:2] == [300, 300]


def test_popup_wins_over_underlying_page_and_page_stays_candidate(tmp_path):
    defs = [
        SceneDef("page", 50, anchors=(Anchor("s.a"),)),
        SceneDef("popup", 100, layer="popup", anchors=(Anchor("s.b"),)),
    ]
    rec, t = recognizer(tmp_path, defs)
    obs = rec.observe(frame_with(t, a=(300, 300), b=(900, 500)))
    assert obs.scene == "popup"
    assert [c.id for c in obs.candidates] == ["page"]


def test_required_anchor_missing_fails_scene(tmp_path):
    defs = [SceneDef("page", 50, anchors=(Anchor("s.a", required=True), Anchor("s.b")))]
    rec, t = recognizer(tmp_path, defs)
    assert rec.observe(frame_with(t, b=(100, 100))).scene == UNKNOWN
    assert rec.observe(frame_with(t, a=(300, 300), b=(900, 500))).scene == "page"


def test_min_optional_requires_multiple_hits(tmp_path):
    defs = [SceneDef("page", 50, min_optional=2, anchors=(Anchor("s.a"), Anchor("s.b"), Anchor("s.c")))]
    rec, t = recognizer(tmp_path, defs)
    assert rec.observe(frame_with(t, a=(100, 100))).scene == UNKNOWN
    assert rec.observe(frame_with(t, a=(100, 100), c=(900, 500))).scene == "page"


def test_excluded_anchor_blocks_scene(tmp_path):
    defs = [SceneDef("page", 50, excludes=("s.b",), anchors=(Anchor("s.a"),))]
    rec, t = recognizer(tmp_path, defs)
    assert rec.observe(frame_with(t, a=(100, 100))).scene == "page"
    assert rec.observe(frame_with(t, a=(100, 100), b=(900, 500))).scene == UNKNOWN


def test_equal_priority_close_scores_flag_ambiguity(tmp_path):
    defs = [SceneDef("one", 50, anchors=(Anchor("s.a"),)), SceneDef("two", 50, anchors=(Anchor("s.b"),))]
    rec, t = recognizer(tmp_path, defs)
    obs = rec.observe(frame_with(t, a=(100, 100), b=(900, 500)))
    assert obs.evidence["ambiguous"] is True
    assert len(obs.candidates) == 1


def test_mutex_scenes_matching_together_flag_conflict(tmp_path):
    defs = [
        SceneDef("one", 60, mutex=("two",), anchors=(Anchor("s.a"),)),
        SceneDef("two", 50, anchors=(Anchor("s.b"),)),
    ]
    rec, t = recognizer(tmp_path, defs)
    obs = rec.observe(frame_with(t, a=(100, 100), b=(900, 500)))
    assert obs.scene == "one"
    assert obs.evidence["mutex_conflicts"] == ["two"] and obs.evidence["ambiguous"] is True


def test_unknown_template_reference_rejected_at_construction(tmp_path):
    with pytest.raises(ValueError):
        recognizer(tmp_path, [SceneDef("page", 50, anchors=(Anchor("s.nope"),))])


def test_ocr_fallback_only_runs_when_templates_fail(tmp_path):
    class FakeOcr:
        calls = 0

        def text(self, ctx, rect, min_score=0.5):
            FakeOcr.calls += 1
            return "TRIGGERWARNING please"

    defs = [
        SceneDef("page", 50, anchors=(Anchor("s.a"),)),
        SceneDef("title", 30, ocr=OcrRule((0, 0, 1920, 1080), ("triggerwarning",))),
    ]
    rec, t = recognizer(tmp_path, defs)
    rec.ocr = FakeOcr()
    assert rec.observe(frame_with(t, a=(100, 100))).scene == "page"
    assert FakeOcr.calls == 0
    assert rec.observe(frame_with(t)).scene == "title"
    assert FakeOcr.calls == 1


def test_scene_toml_ocr_keywords_ignore_case_and_spaces(tmp_path):
    f = tmp_path / "s.toml"
    f.write_text(
        '[[scene]]\nname = "t"\npriority = 1\nocr = { roi = [0, 0, 10, 10], any = ["Trigger Warning"] }\n',
        encoding="utf-8",
    )
    assert load_scene_defs(f)[0].ocr.any == ("triggerwarning",)


# ---- 真實資源：scenes.toml 完整性與離線回歸 ----

def test_scenes_toml_references_only_existing_templates():
    build_recognizer(with_ocr=False)  # 建構時會驗證所有錨點與 mutex


def test_scenes_toml_covers_required_scenes():
    names = {d.name for d in load_scene_defs(SCENES_TOML)}
    required = {"title", "loading", "lobby", "md_entry", "team_select", "init_gift", "theme_pack", "map",
                "battle_select", "battle_active", "event", "shop", "reward_card", "gift_get", "rest",
                "settlement", "defeat", "popup"}
    assert required <= names


def _cases(subdir):
    manifest = FIXTURES / subdir / "manifest.json"
    if not manifest.exists():
        return []
    return json.loads(manifest.read_text(encoding="utf-8"))["fixtures"]


@pytest.fixture(scope="module")
def real_recognizer():
    return build_recognizer(with_ocr=False)


@pytest.mark.parametrize("entry", _cases("aalc"), ids=lambda e: e["file"])
def test_aalc_fullscreen_fixture_recognised(real_recognizer, entry):
    img = read_image(FIXTURES / "aalc" / entry["file"])
    assert img is not None
    obs = real_recognizer.observe(frame_from_image(img), use_ocr=False)
    assert obs.scene == entry["expected_scene"], obs.evidence["hits"]


@pytest.fixture(scope="module")
def ocr_recognizer():
    return build_recognizer(with_ocr=True)


@pytest.mark.parametrize("entry", _cases("live"), ids=lambda e: e["file"])
def test_live_capture_fixture_recognised(request, entry):
    # entry["ocr"]=true 的 fixture 靠 OCR 後備辨識（較慢，需載入模型）
    rec = request.getfixturevalue("ocr_recognizer" if entry.get("ocr") else "real_recognizer")
    img = read_image(FIXTURES / "live" / entry["file"])
    assert img is not None
    obs = rec.observe(frame_from_image(img), use_ocr=bool(entry.get("ocr")))
    assert obs.scene == entry["expected_scene"], obs.evidence["hits"]
    assert obs.evidence["ambiguous"] is False
