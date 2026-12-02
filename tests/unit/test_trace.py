import json

import numpy as np

from limbus_auto.diagnostics.trace import Trace


def img(v):
    return np.full((8, 8, 3), v, dtype=np.uint8)


def test_ring_buffer_keeps_only_latest_frames(tmp_path):
    tr = Trace("r1", tmp_path, max_frames=3)
    for i in range(5):
        tr.add_frame(i, img(i))
    assert tr.frame_ids == [2, 3, 4]


def test_default_buffer_is_30_frames(tmp_path):
    tr = Trace("r1", tmp_path)
    for i in range(40):
        tr.add_frame(i, img(i))
    assert len(tr.frame_ids) == 30


def test_dump_writes_events_frames_and_versions(tmp_path):
    tr = Trace("run42", tmp_path, max_frames=2, versions={"app": "0.1.0"})
    tr.event("action", name="click", x=1)
    tr.add_frame(7, img(10))
    tr.add_frame(8, img(20))
    out = tr.dump("defeat")
    lines = (out / "events.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(lines[0])["name"] == "click"
    assert sorted(p.name for p in (out / "frames").iterdir()) == ["000007.png", "000008.png"]
    info = json.loads((out / "info.json").read_text(encoding="utf-8"))
    assert info["reason"] == "defeat" and info["app"] == "0.1.0" and out.parent.name == "run42"


def test_dump_with_no_frames_still_writes_events(tmp_path):
    tr = Trace("r", tmp_path)
    tr.event("x")
    assert (tr.dump("t") / "events.jsonl").exists()


def test_each_dump_goes_to_its_own_directory(tmp_path):
    tr = Trace("r", tmp_path, max_frames=2)
    tr.add_frame(1, img(1))
    first = tr.dump("a")
    tr.add_frame(2, img(2))
    second = tr.dump("b")
    assert first != second and first.exists() and second.exists()


def test_replay_reads_only_frames_listed_in_manifest(tmp_path):
    from limbus_auto.diagnostics.replay import DirectoryCapture
    tr = Trace("r", tmp_path, max_frames=2)
    for i in (1, 2):
        tr.add_frame(i, img(i * 10))
    tr.dump("a")
    for i in (3, 4):
        tr.add_frame(i, img(i * 10))
    second = tr.dump("b")
    cap = DirectoryCapture(second)
    vals = [cap.capture().image[0, 0, 0] for _ in range(2)]
    assert vals == [30, 40]
    assert cap.capture().error == "exhausted"


def test_dump_raises_when_image_cannot_be_written(tmp_path):
    import pytest
    tr = Trace("r", tmp_path)
    tr.add_frame(1, np.zeros((0, 0, 3), np.uint8))
    with pytest.raises(Exception):
        tr.dump("x")


def test_new_trace_instance_does_not_overwrite_previous_dumps(tmp_path):
    a = Trace("r", tmp_path).dump("a")
    b = Trace("r", tmp_path).dump("b")
    assert a != b


def test_keyframe_is_written_immediately_downscaled_with_event_seq_in_name(tmp_path):
    tr = Trace("r", tmp_path)
    tr.event("observe")
    tr.event("act")
    path = tr.keyframe("act_click shop:buy/x", np.zeros((1080, 1920, 3), np.uint8))
    assert path.parent.name == "keyframes" and path.name.startswith("000001_act_click_shop_buy_x")
    import cv2
    assert cv2.imread(str(path)).shape[:2] == (540, 960)


def test_keyframes_are_bounded(tmp_path):
    tr = Trace("r", tmp_path, max_keyframes=3)
    for i in range(6):
        tr.event("e")
        tr.keyframe(f"k{i}", img(1))
    assert len(list((tr.dir / "keyframes").iterdir())) == 3


def test_event_records_sequence_numbers(tmp_path):
    tr = Trace("r", tmp_path)
    tr.event("a")
    tr.event("b")
    assert [e["seq"] for e in tr.events] == [0, 1]
