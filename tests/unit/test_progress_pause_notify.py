from limbus_auto.diagnostics.replay import FakeInput, VirtualClock
from limbus_auto.domain.states import TerminationReason as T
from limbus_auto.notify import ToastNotifier, notify_async
from limbus_auto.runtime.pause import PauseController
from limbus_auto.runtime.progress import ProgressMonitor


def feed(pm, scenes):
    return [pm.observe(s) for s in scenes]


def test_scene_change_resets_the_stall_timer():
    clock = VirtualClock()
    pm = ProgressMonitor(clock, default_limit=10)
    pm.observe("lobby")
    clock.advance(9)
    assert pm.observe("lobby") is None
    pm.observe("md_entry")
    clock.advance(9)
    assert pm.observe("md_entry") is None


def test_same_scene_beyond_limit_is_timeout():
    clock = VirtualClock()
    pm = ProgressMonitor(clock, default_limit=10)
    pm.observe("lobby")
    clock.advance(10.5)
    v = pm.observe("lobby")
    assert v.reason is T.TIMEOUT and "lobby" in v.detail


def test_unknown_scene_beyond_limit_is_unknown_not_timeout():
    clock = VirtualClock()
    pm = ProgressMonitor(clock)
    pm.observe("unknown")
    clock.advance(21)
    assert pm.observe("unknown").reason is T.UNKNOWN


def test_per_scene_limit_overrides_default():
    clock = VirtualClock()
    pm = ProgressMonitor(clock, scene_limits={"battle_active": 900})
    pm.observe("battle_active")
    clock.advance(800)
    assert pm.observe("battle_active") is None


def test_same_action_repeat_over_limit_is_flagged():
    pm = ProgressMonitor(VirtualClock(), max_repeat=3)
    pm.observe("shop")
    key = ("shop", "click", (1.0, 2.0))
    assert [pm.acted(key) for _ in range(3)] == [None, None, None]
    assert pm.acted(key).reason is T.UNKNOWN


def test_different_action_resets_repeat_count():
    pm = ProgressMonitor(VirtualClock(), max_repeat=2)
    pm.observe("battle_select")
    for k in (("s", "key", "p"), ("s", "key", "enter")) * 5:
        assert pm.acted(k) is None


def test_a_b_a_b_loop_detected_after_three_cycles():
    pm = ProgressMonitor(VirtualClock())
    out = feed(pm, ["lobby", "md_entry", "lobby", "md_entry", "lobby"])
    assert all(v is None for v in out)
    v = pm.observe("md_entry")
    assert v is not None and v.detail.startswith("scene_loop")


def test_three_scene_cycle_detected():
    pm = ProgressMonitor(VirtualClock())
    out = feed(pm, ["a", "b", "c"] * 3)
    assert out[-1] is not None and out[-1].detail.startswith("scene_loop")


def test_legit_progression_is_not_a_loop():
    pm = ProgressMonitor(VirtualClock())
    assert all(v is None for v in feed(pm, ["lobby", "md_entry", "starlight", "team_select", "init_gift", "map"]))


def test_battle_cycle_is_exempt_from_loop_detection():
    pm = ProgressMonitor(VirtualClock())
    assert all(v is None for v in feed(pm, ["battle_select", "battle_active"] * 6))


def test_reset_clears_history():
    pm = ProgressMonitor(VirtualClock())
    feed(pm, ["lobby", "md_entry", "lobby", "md_entry", "lobby"])
    pm.reset()
    assert pm.observe("md_entry") is None


# ---------------- pause ----------------
def test_takeover_pauses_without_releasing_input_in_hook():
    inp = FakeInput()
    p = PauseController(inp)
    p.takeover()
    assert p.paused and inp.released == 0 and p.reason.startswith("user_takeover")


def test_takeover_records_event_source():
    class Ev:
        source = "mouse"

    p = PauseController(FakeInput())
    p.takeover(Ev())
    assert p.reason == "user_takeover:mouse"


def test_takeover_records_timestamp():
    clock = VirtualClock()
    p = PauseController(FakeInput(), clock=clock)
    clock.advance(1.5)
    p.takeover()
    assert p.last_takeover_at == 1.5


def test_auto_resume_only_after_idle():
    clock = VirtualClock()
    p = PauseController(FakeInput(), clock=clock)
    p.takeover()
    assert not p.auto_resume(3.0, clock())
    clock.advance(2.9)
    assert not p.auto_resume(3.0, clock())
    clock.advance(0.1)
    assert p.auto_resume(3.0, clock())
    assert not p.paused and p.generation == 1


def test_auto_resume_noop_when_not_paused():
    clock = VirtualClock()
    p = PauseController(FakeInput(), clock=clock)
    assert not p.auto_resume(3.0, clock())


def test_auto_resume_race_new_takeover_resets_idle():
    clock = VirtualClock()
    p = PauseController(FakeInput(), clock=clock)
    p.takeover()
    clock.advance(3.0)
    p.takeover()  # 模擬前景切換期間又有真人輸入
    assert not p.auto_resume(3.0, clock())
    clock.advance(3.0)
    assert p.auto_resume(3.0, clock())


def test_resume_bumps_generation_only_once():
    p = PauseController(FakeInput())
    p.takeover()
    g = p.generation
    p.resume()
    p.resume()
    assert not p.paused and p.generation == g + 1


def test_resume_without_pause_does_nothing():
    p = PauseController(FakeInput())
    p.resume()
    assert p.generation == 0


# ---------------- notify ----------------
def test_notify_async_swallows_notifier_errors():
    errors = []

    class Bad:
        def notify(self, t, m):
            raise RuntimeError("no toast")

    th = notify_async(Bad(), "t", "m", on_error=errors.append)
    th.join(2)
    assert len(errors) == 1


def test_notify_async_without_notifier_is_noop():
    assert notify_async(None, "t", "m") is None


def test_notify_async_delivers_title_and_message():
    got = []

    class Ok:
        def notify(self, t, m):
            got.append((t, m))

    notify_async(Ok(), "stop", "defeat").join(2)
    assert got == [("stop", "defeat")]


def test_toast_notifier_with_everything_off_does_nothing():
    ToastNotifier(toast=False, sound=False).notify("t", "m")


def test_slow_decision_rechecks_screen_and_drops_stale_action(tmp_path):
    # Codex 審查 #1：決策（OCR）期間畫面換了 → 送出前重看，舊座標的動作作廢
    from limbus_auto.domain.actions import ActionKind
    from limbus_auto.domain.steps import Act, Expect, Stop
    from limbus_auto.domain.states import TerminationReason
    from tests.run_helpers import CountingCapture, Rig, ScriptedSensor

    sensor = ScriptedSensor([("shop", {}), ("event", {}), ("event", {})])
    rig = Rig(tmp_path, CountingCapture(), sensor)

    class Slow:
        def on_resume(self):
            pass

        def step(self, view):
            if view.scene == "shop":
                rig.clock.advance(3.0)  # 模擬慢 OCR
                return Act(ActionKind.CLICK, "shop:buy", Expect(check=lambda v: True, timeout=1.0, description="x"),
                           point=(960.0, 540.0))
            return Stop(TerminationReason.UNKNOWN, f"saw:{view.scene}")

    res = rig.run(Slow())
    assert res.detail == "saw:event" and rig.sent == []
    assert any(e["kind"] == "stale_decision" for e in rig.trace.events)


def test_rejected_action_does_not_count_as_a_repeat():
    # live 12/03：GUI 按「繼續」後遊戲不在前景，同一動作被拒絕 4 次就被判成 repeated_action
    pm = ProgressMonitor(VirtualClock(), max_repeat=3)
    pm.observe("event")
    key = ("event", "click", (1390.0, 330.0))
    for _ in range(5):
        assert pm.acted(key) is None
        pm.unacted()
    assert [pm.acted(key) for _ in range(3)] == [None, None, None]
    assert pm.acted(key).reason is T.UNKNOWN
