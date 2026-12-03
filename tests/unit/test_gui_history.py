import json
import shutil
from pathlib import Path
from types import SimpleNamespace

from limbus_auto.gui.bridge import Bridge

PROFILE = Path(__file__).resolve().parents[2] / "profiles" / "default.toml"


def make(tmp_path, **kw):
    prof = tmp_path / "p.toml"
    shutil.copy(PROFILE, prof)
    return Bridge(lambda *a: None, prof, tmp_path / "traces", **kw)


def fake_run(root, name, frames=("000001_a.jpg", "000002_b.jpg"), events=None):
    d = root / "traces" / name
    (d / "keyframes").mkdir(parents=True)
    for f in frames:
        (d / "keyframes" / f).write_bytes(b"\xff\xd8jpg")
    if events is not None:
        (d / "dump_000").mkdir()
        (d / "dump_000" / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
    return d


def test_list_runs_newest_first_and_stop(tmp_path):
    fake_run(tmp_path, "run_20261203_100000", events=[
        {"kind": "decision", "scene": "lobby", "step": "Act", "reason": "lobby:drive"},
        {"kind": "stop", "reason": "completed", "detail": "run_end_done"}])
    fake_run(tmp_path, "run_20261203_110000_r2")
    runs = make(tmp_path).list_runs()
    assert [r["id"] for r in runs] == ["run_20261203_110000_r2", "run_20261203_100000"]
    assert runs[0]["finished"] is False and "進行中" in runs[0]["reason"]
    assert runs[1]["reason"] == "completed" and runs[1]["detail"] == "run_end_done"
    assert runs[1]["start"] == "2026-12-03 10:00:00" and runs[1]["keyframes"] == 2


def test_list_runs_no_dir(tmp_path):
    assert make(tmp_path).list_runs() == []


def test_run_detail_and_image(tmp_path):
    fake_run(tmp_path, "run_20261203_100000", events=[
        {"kind": "observe"}, {"kind": "decision", "scene": "lobby", "step": "Act", "reason": "r1"}])
    b = make(tmp_path)
    d = b.run_detail("run_20261203_100000")
    assert d["ok"] and d["decisions"] == [{"scene": "lobby", "step": "Act", "reason": "r1"}]
    assert d["keyframes"] == ["000001_a.jpg", "000002_b.jpg"]
    img = b.keyframe_image("run_20261203_100000", "000002_b.jpg")
    assert img["ok"] and img["data_url"].startswith("data:image/jpeg;base64,")


def test_keyframe_cap(tmp_path):
    fake_run(tmp_path, "run_20261203_100000", frames=[f"{i:06d}_x.jpg" for i in range(80)])
    d = make(tmp_path).run_detail("run_20261203_100000")
    assert len(d["keyframes"]) == 60 and d["total_keyframes"] == 80 and d["keyframes"][-1] == "000079_x.jpg"


def test_traversal_rejected(tmp_path):
    fake_run(tmp_path, "run_20261203_100000")
    (tmp_path / "secret.jpg").write_bytes(b"x")
    b = make(tmp_path)
    for rid in ("..", "../traces", "run_x/../..", "/etc", "run_20261203_100000/keyframes", 5):
        assert b.run_detail(rid)["ok"] is False
    for name in ("../../secret.jpg", "..\\x.jpg", "nope.jpg", "000001_a.jpg/.."):
        assert b.keyframe_image("run_20261203_100000", name)["ok"] is False
    assert b.keyframe_image("../", "000001_a.jpg")["ok"] is False


def test_detect_window(tmp_path):
    class W:
        def __init__(self, hwnd, ok, issues=(), w=0, h=0):
            self.hwnd, self.r = hwnd, SimpleNamespace(ok=ok, issues=issues, width=w, height=h)

        def find(self):
            return self.hwnd

        def check_supported(self):
            return self.r

    r = make(tmp_path, window_factory=lambda: W(0, False)).detect_window()
    assert r["ok"] and not r["found"] and r["issues"] == ["no_window"]
    r = make(tmp_path, window_factory=lambda: W(7, True, (), 1920, 1080)).detect_window()
    assert r["found"] and r["supported"] and (r["width"], r["height"]) == (1920, 1080)
    r = make(tmp_path, window_factory=lambda: W(7, False, ("not_16_9",), 1000, 900)).detect_window()
    assert not r["supported"] and r["issues"] == ["not_16_9"]

    def boom():
        raise RuntimeError("x")
    assert make(tmp_path, window_factory=boom).detect_window()["ok"] is False


def test_test_toast_uses_profile(tmp_path):
    sent = []

    class N:
        def notify(self, t, m):
            sent.append((t, m))

    got = []
    r = make(tmp_path, notifier_factory=lambda toast, sound: (got.append((toast, sound)), N())[1]).test_toast()
    assert r["ok"] and len(sent) == 1 and got == [(r["toast"], r["sound"])]


def test_catalog_status_and_update_with_injected_sync(tmp_path):
    import json
    import time

    from limbus_auto.gui.bridge import Bridge

    cat = tmp_path / "catalog"
    cat.mkdir()
    (cat / "meta.json").write_text(json.dumps({"fetched_at": "2026-12-02T02:45:59+00:00",
                                               "counts": {"gifts": 967}, "warnings": []}), encoding="utf-8")
    calls = []

    def fake_sync(out, log):
        calls.append(out)
        return {"diff": {"gifts": {"added": ["new_gift"], "removed": [], "changed": []}}, "meta": {}}

    b = Bridge(lambda *a: None, tmp_path / "p.toml", tmp_path / "traces", catalog_dir=cat, catalog_sync=fake_sync)
    st = b.catalog_status()
    assert st["counts"] == {"gifts": 967} and st["job"]["state"] == "idle"
    assert b.update_catalog()["ok"]
    for _ in range(100):
        if b.catalog_status()["job"]["state"] != "running":
            break
        time.sleep(0.01)
    job = b.catalog_status()["job"]
    assert job["state"] == "done" and "+ new_gift" in job["text"] and calls == [cat]


def test_catalog_update_refused_while_a_run_is_active(tmp_path):
    from types import SimpleNamespace

    from limbus_auto.gui.bridge import Bridge

    b = Bridge(lambda *a: None, tmp_path / "p.toml", tmp_path / "traces", catalog_dir=tmp_path,
               catalog_sync=lambda out, log: (_ for _ in ()).throw(AssertionError("must not sync")))
    b._session = SimpleNamespace(status=lambda: {"running": True})
    assert not b.update_catalog()["ok"]
