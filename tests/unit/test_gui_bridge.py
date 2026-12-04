import json
import shutil
from pathlib import Path
from types import SimpleNamespace

from limbus_auto.config import schema
from limbus_auto.gui.bridge import Bridge

PROFILE = Path(__file__).resolve().parents[2] / "profiles" / "default.toml"


class FakeSession:
    def __init__(self, runs, dry_run, log, trace=None):
        self.runs, self.dry_run, self.log, self.trace = runs, dry_run, log, trace
        self.running = False
        self.paused = False
        self.calls = []

    def start(self):
        if self.running:
            return False
        self.running = True
        self.log("game window not found")
        self.log("result: completed detail=run_end_done")
        return True

    def stop(self):
        self.calls.append("stop")
        self.running = False

    def resume(self):
        self.calls.append("resume")
        self.paused = False

    def status(self):
        return {"running": self.running, "paused": self.paused, "pause_reason": "user_takeover:mouse" if self.paused else "",
                "run_index": 1, "run_total": self.runs or 1, "last_result": None, "dry_run": self.dry_run}


def make(tmp_path, trace=None):
    prof = tmp_path / "p.toml"
    shutil.copy(PROFILE, prof)
    made = []

    def factory(runs, dry_run, log):
        s = FakeSession(runs, dry_run, log, trace)
        made.append(s)
        return s

    return Bridge(factory, prof, tmp_path / "traces"), made, prof


def test_settings_round_trip(tmp_path):
    b, _, prof = make(tmp_path)
    cur = b.get_settings()["settings"]
    assert cur["team_slot"] == 2 and cur["weight_mode"] == "weighted"
    r = b.save_settings({"team_slot": 3, "weight_mode": "lexicographic", "act_delay": [0.2, 0.9],
                         "keyword_weights": {"bleed": 5, "charge": 1}, "theme_whitelist": ["A"]})
    assert r["ok"], r
    s = schema.load(prof)  # 真的寫進檔，且其他欄位保留
    assert (s.team_slot, s.weight_mode, s.act_delay, s.theme_whitelist) == (3, "lexicographic", [0.2, 0.9], ["A"])
    assert list(s.keyword_weights) == ["bleed", "charge"]  # 順位保留
    assert "Automated Factory" in s.theme_blacklist and s.theme_blacklist[0] == "The Wedge in the Wake of Dawnbreak"
    assert s.settlement_consume is True
    assert b.get_settings()["settings"]["team_slot"] == 3


def test_save_settings_validation_errors_do_not_touch_file(tmp_path):
    b, _, prof = make(tmp_path)
    before = prof.read_text(encoding="utf-8")
    for bad in ({"weight_mode": "nope"}, {"team_slot": 0}, {"act_delay": [2, 1]}, {"runs": "3"},
                {"bogus": 1}, {"team_slot": True}, {"keyword_weights": {"a": 1.5}}, {"act_delay": ["a", "b"]}):
        r = b.save_settings(bad)
        assert r["ok"] is False and r["error"], bad
    assert b.save_settings("x")["ok"] is False
    assert prof.read_text(encoding="utf-8") == before


def test_status_and_log_flow(tmp_path):
    b, made, _ = make(tmp_path)
    assert b.get_status()["state"] == "idle"
    assert b.resume()["ok"] is False and b.stop()["ok"] is False
    assert b.start(0)["ok"] is False  # 輪數驗證
    assert b.start(3, True) == {"ok": True}
    s = made[0]
    assert (s.runs, s.dry_run) == (3, True)
    assert b.get_status()["state"] == "running" and b.get_status()["run_total"] == 3
    assert b.start(1)["ok"] is False  # 執行中不能再開
    s.paused = True
    st = b.get_status()
    assert st["state"] == "paused" and st["pause_reason"].startswith("user_takeover")
    assert b.resume()["ok"] and s.calls == ["resume"]
    assert b.stop()["ok"] and s.calls == ["resume", "stop"]
    assert b.get_status()["state"] == "idle"

    log = b.get_log(0)
    texts = [(l["level"], l["text"]) for l in log["lines"]]
    assert ("ERROR", "game window not found") in texts and ("INFO", "result: completed detail=run_end_done") in texts
    assert b.get_log(log["next"]) == {"next": log["next"], "lines": []}  # 游標之後沒有新行
    b._append_log("note: x\nsecond")
    more = b.get_log(log["next"])
    assert [l["text"] for l in more["lines"]] == ["note: x", "second"] and more["lines"][0]["level"] == "WARN"


def test_log_is_bounded_with_monotonic_cursor(tmp_path, monkeypatch):
    import limbus_auto.gui.bridge as br

    monkeypatch.setattr(br, "LOG_LIMIT", 5)
    b, _, _ = make(tmp_path)
    for i in range(12):
        b._append_log(f"l{i}")
    r = b.get_log(0)
    assert r["next"] == 12 and [l["text"] for l in r["lines"]] == [f"l{i}" for i in range(7, 12)]
    assert [l["text"] for l in b.get_log(10)["lines"]] == ["l10", "l11"]


def _frame(d: Path, name: str, data: bytes):
    (d / "keyframes").mkdir(parents=True, exist_ok=True)
    (d / "keyframes" / name).write_bytes(data)


def test_latest_keyframe_from_session_trace_and_fallback(tmp_path):
    b, _, _ = make(tmp_path)
    assert b.latest_keyframe()["ok"] is False  # 沒有 traces
    old, new = tmp_path / "traces" / "run_a", tmp_path / "traces" / "run_b"
    _frame(old, "000001_scene_x.jpg", b"old")
    _frame(new, "000002_scene_menu.jpg", b"AAA")
    _frame(new, "000010_act_click_start.jpg", b"BBB")
    import os
    os.utime(old, (1, 1))
    r = b.latest_keyframe()  # 沒 session：取最新的 trace 目錄、最大序號
    assert r["name"] == "000010_act_click_start.jpg" and r["label"] == "act_click_start"
    assert r["data_url"] == "data:image/jpeg;base64,QkJC"
    assert b.latest_keyframe(known=r["name"]) == {"ok": True, "name": r["name"], "label": r["label"], "unchanged": True,
                                                  "hits": [], "base_size": [1920, 1080]}
    assert r["hits"] == [] and r["base_size"] == [1920, 1080]
    # 有 session 時用它的 trace 目錄
    b2, _, _ = make(tmp_path, trace=SimpleNamespace(dir=old, events=[]))
    b2.start(1)
    assert b2.latest_keyframe()["name"] == "000001_scene_x.jpg"


def test_recent_decisions(tmp_path):
    evs = [{"kind": "observe", "seq": 0}, {"kind": "decision", "seq": 1, "step": "Pick", "point": (1.0, 2.0)},
           {"kind": "act", "seq": 2, "reason": "r"}, {"kind": "decision", "seq": 3, "obj": object.__name__}]
    b, _, _ = make(tmp_path, trace=SimpleNamespace(dir=tmp_path, events=evs))
    assert b.recent_decisions(5) == []  # 還沒 start 沒有 session
    b.start(1)
    got = b.recent_decisions(2)
    assert [e["seq"] for e in got] == [2, 3]
    assert [e["seq"] for e in b.recent_decisions(10)] == [1, 2, 3]
    assert b.recent_decisions(10)[0]["point"] == [1.0, 2.0]


def test_keywordless_weight_saves_and_unknown_keyword_is_rejected(tmp_path):
    b, _, prof = make(tmp_path)
    ok = b.save_settings({"keyword_weights": {"charge": 4, "keywordless": 0, "other": 1}})
    assert ok["ok"] and schema.load(prof).keyword_weights == {"charge": 4, "keywordless": 0, "other": 1}
    before = prof.read_text(encoding="utf-8")
    bad = b.save_settings({"keyword_weights": {"chrage": 3}})
    assert not bad["ok"] and prof.read_text(encoding="utf-8") == before


def test_latest_keyframe_hits_from_session_events_and_dump(tmp_path):
    hit = {"scene": "menu", "anchor": "btn", "box": [10, 20, 30, 40], "score": 0.9}
    d = tmp_path / "traces" / "run_h"
    _frame(d, "000003_scene_menu.jpg", b"A")
    _frame(d, "000007_act_click_x.jpg", b"B")
    evs = [{"kind": "observe", "seq": 4, "hits": [hit], "keyframe": "000003_scene_menu.jpg"},
           {"kind": "observe", "seq": 6, "hits": [{**hit, "anchor": "later"}]}]
    b, _, _ = make(tmp_path, trace=SimpleNamespace(dir=d, events=evs))
    b.start(1)
    # act 關鍵幀沒有 keyframe 欄位：取序號 <= 7 的最近 observe
    assert b.latest_keyframe()["hits"][0]["anchor"] == "later"
    assert b._hits_for(d, "000003_scene_menu.jpg") == [hit]
    assert b._hits_for(d, "nonsense.jpg") == []
    # 事後（無 session）從 dump events.jsonl 讀
    (d / "dump_000").mkdir()
    (d / "dump_000" / "events.jsonl").write_text(json.dumps(evs[0]) + chr(10), encoding="utf-8")
    b2, _, _ = make(tmp_path)
    assert b2._hits_for(d, "000003_scene_menu.jpg") == [hit]
