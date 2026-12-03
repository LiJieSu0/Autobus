from tests.run_helpers import CountingCapture, Rig, ScriptedSensor
from limbus_auto.runtime.controller import _box_hits


def test_observe_event_carries_box_hits_and_keyframe(tmp_path):
    sensor = ScriptedSensor([("menu", {"btn": (10, 20, 30, 40)}), ("menu", {"btn": (10, 20, 30, 40)})])
    rig = Rig(tmp_path, CountingCapture(), sensor)
    rig.controller._observe()
    rig.controller._observe()
    obs = [e for e in rig.trace.events if e["kind"] == "observe"]
    assert obs[0]["hits"] == [{"scene": "menu", "anchor": "btn", "box": [10, 20, 30, 40], "score": 1.0}]
    assert obs[0]["keyframe"].endswith("_scene_menu.jpg")  # 場景切換才有關鍵幀
    assert "keyframe" not in obs[1] and obs[1]["hits"]


def test_box_hits_skips_ocr_and_bad_input():
    assert _box_hits(None) == []
    got = _box_hits({"s": [{"ocr": "hi"}, {"anchor": "a", "box": [1.4, 2, 3, 4], "score": 0.123456}]})
    assert got == [{"scene": "s", "anchor": "a", "box": [1, 2, 3, 4], "score": 0.123}]
