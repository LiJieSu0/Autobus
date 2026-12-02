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
    assert info["reason"] == "defeat" and info["app"] == "0.1.0" and out.name == "run42"


def test_dump_with_no_frames_still_writes_events(tmp_path):
    tr = Trace("r", tmp_path)
    tr.event("x")
    assert (tr.dump("t") / "events.jsonl").exists()
