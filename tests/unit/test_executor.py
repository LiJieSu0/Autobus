import pytest

from limbus_auto.diagnostics.replay import FakeInput, VirtualClock
from limbus_auto.domain.actions import ActionIntent, ActionKind
from limbus_auto.imaging.frame import ClientGeometry, WindowSnapshot
from limbus_auto.runtime.cancellation import CancellationToken
from limbus_auto.runtime.executor import ActionExecutor, ActionRejected
from limbus_auto.runtime.stop_handler import make_stop_handler


class FakeWindow:
    def __init__(self):
        self.version = 1
        self.generation = 1
        self.foreground = True
        self.g = ClientGeometry(100, 200, 1280, 720)
        self.on_snapshot = None  # 測試鉤子：每次 snapshot 前呼叫

    def snapshot(self):
        if self.on_snapshot:
            self.on_snapshot()
        return WindowSnapshot(1, self.generation, self.g, self.version)

    def is_foreground(self):
        return self.foreground


@pytest.fixture
def env():
    win, inp, clock = FakeWindow(), FakeInput(), VirtualClock(10.0)
    return win, inp, clock, ActionExecutor(inp, win, clock), CancellationToken()


def click(version=1, deadline=None, point=(960, 540), kind=ActionKind.CLICK, generation=None):
    return ActionIntent(kind, 1, version, point=point, deadline=deadline, generation=generation)


def test_click_converts_base_to_screen_and_returns_receipt(env):
    win, inp, clock, ex, cancel = env
    r = ex.execute(click(), cancel)
    assert inp.calls == [("click", (100 + 640, 200 + 360))]
    assert r.sent_at == 10.0


def test_key_intent_sends_key(env):
    _, inp, _, ex, cancel = env
    ex.execute(ActionIntent(ActionKind.KEY, 1, 1, key="p"), cancel)
    assert inp.calls == [("key", "p")]


def test_rejects_after_stop(env):
    _, inp, _, ex, cancel = env
    cancel.cancel("F10")
    with pytest.raises(ActionRejected) as e:
        ex.execute(click(), cancel)
    assert e.value.reason == "stopped" and inp.calls == []


def test_rejects_stale_geometry_version(env):
    win, inp, _, ex, cancel = env
    win.version = 2
    with pytest.raises(ActionRejected) as e:
        ex.execute(click(version=1), cancel)
    assert e.value.reason == "geometry_changed" and inp.calls == []


def test_rejects_stale_generation_even_if_version_matches(env):
    win, inp, _, ex, cancel = env
    win.generation = 2
    with pytest.raises(ActionRejected) as e:
        ex.execute(click(generation=1), cancel)
    assert e.value.reason == "geometry_changed" and inp.calls == []


def test_rejects_when_geometry_changes_between_check_and_dispatch(env):
    win, inp, _, ex, cancel = env
    calls = {"n": 0}

    def bump():
        calls["n"] += 1
        if calls["n"] == 2:  # 第二次 snapshot 發生在派送前的 guard
            win.version = 2

    win.on_snapshot = bump
    with pytest.raises(ActionRejected) as e:
        ex.execute(click(), cancel)
    assert e.value.reason == "geometry_changed" and inp.calls == []


def test_rejects_when_stopped_between_check_and_dispatch(env):
    win, inp, _, ex, cancel = env
    calls = {"n": 0}

    def stop_midway():
        calls["n"] += 1
        if calls["n"] == 2:
            cancel.cancel("F10")

    win.on_snapshot = stop_midway
    with pytest.raises(ActionRejected) as e:
        ex.execute(click(), cancel)
    assert e.value.reason == "stopped" and inp.calls == []


def test_rejects_when_game_not_foreground(env):
    win, inp, _, ex, cancel = env
    win.foreground = False
    with pytest.raises(ActionRejected) as e:
        ex.execute(click(), cancel)
    assert e.value.reason == "not_foreground" and inp.calls == []


def test_rejects_when_foreground_lost_before_dispatch(env):
    win, inp, _, ex, cancel = env
    calls = {"n": 0}

    def lose_focus():
        calls["n"] += 1
        if calls["n"] == 2:
            win.foreground = False

    win.on_snapshot = lose_focus
    with pytest.raises(ActionRejected) as e:
        ex.execute(ActionIntent(ActionKind.KEY, 1, 1, key="p"), cancel)
    assert e.value.reason == "not_foreground" and inp.calls == []


def test_rejects_expired_intent(env):
    _, inp, clock, ex, cancel = env
    with pytest.raises(ActionRejected) as e:
        ex.execute(click(deadline=9.0), cancel)
    assert e.value.reason == "expired" and inp.calls == []


def test_rejects_click_without_point(env):
    _, _, _, ex, cancel = env
    with pytest.raises(ActionRejected):
        ex.execute(ActionIntent(ActionKind.CLICK, 1, 1), cancel)


def test_rejects_unknown_action_kind_instead_of_clicking(env):
    _, inp, _, ex, cancel = env
    with pytest.raises(ActionRejected) as e:
        ex.execute(click(kind="swipe"), cancel)
    assert e.value.reason == "invalid_kind" and inp.calls == []


def test_string_kind_matching_enum_value_is_accepted_as_that_kind(env):
    _, inp, _, ex, cancel = env
    ex.execute(click(kind="move"), cancel)
    assert inp.calls[0][0] == "move"


@pytest.mark.parametrize("pt", [(-1, 0), (0, -5), (1920, 0), (0, 1080), (float("nan"), 1),
                                (1, float("inf")), ("a", 1), (1,)])
def test_rejects_invalid_or_out_of_range_points(env, pt):
    _, inp, _, ex, cancel = env
    with pytest.raises(ActionRejected) as e:
        ex.execute(click(point=pt), cancel)
    assert e.value.reason == "invalid_intent" and inp.calls == []


def test_edge_point_is_clamped_inside_client_area(env):
    _, inp, _, ex, cancel = env
    ex.execute(click(point=(1919.99, 1079.99)), cancel)
    x, y = inp.calls[0][1]
    assert x <= 100 + 1280 - 1 and y <= 200 + 720 - 1


def test_rejects_key_not_in_allowed_set(env):
    _, inp, _, ex, cancel = env
    with pytest.raises(ActionRejected):
        ex.execute(ActionIntent(ActionKind.KEY, 1, 1, key="f4"), cancel)
    assert inp.calls == []


def test_stop_handler_latches_gate_and_halts_input():
    inp, cancel = FakeInput(), CancellationToken()
    make_stop_handler(cancel, inp)()
    assert cancel.cancelled and inp.halted == 1


def drag_intent(point=(100, 100), point2=(100, 450), duration=0.5):
    return ActionIntent(ActionKind.DRAG, 1, 1, point=point, point2=point2, duration=duration)


def test_drag_converts_both_endpoints_to_screen(env):
    win, inp, clock, ex, cancel = env
    ex.execute(drag_intent(), cancel)
    assert inp.calls == [("drag", (100 + 67, 200 + 67), (100 + 67, 200 + 300), 0.5)]


@pytest.mark.parametrize("p1,p2,dur", [((100, 100), None, 0.5), ((100, 100), (100, 1080), 0.5),
                                       ((-1, 5), (5, 5), 0.5), ((100, 100), (100, 400), 0)])
def test_drag_with_bad_endpoints_or_duration_is_rejected(env, p1, p2, dur):
    win, inp, clock, ex, cancel = env
    with pytest.raises(ActionRejected) as e:
        ex.execute(drag_intent(p1, p2, dur), cancel)
    assert e.value.reason == "invalid_intent" and inp.calls == []


def test_takeover_mid_action_rejects_before_any_further_input():
    # Codex 審查 #2：接管後已提交的動作不能繼續送（guard 每次 move／down 前都看暫停）
    from limbus_auto.runtime.dispatcher import InputDispatcher
    from tests.unit.test_dispatcher import FakeLow

    low = FakeLow()
    disp = InputDispatcher(low)
    state = {"paused": False}
    real_move = low.mouse_move

    def move_then_takeover(pt):
        real_move(pt)
        state["paused"] = True  # 使用者在拖曳第一段後動了滑鼠

    low.mouse_move = move_then_takeover
    ex = ActionExecutor(disp, FakeWindow(), paused=lambda: state["paused"])
    try:
        with pytest.raises(ActionRejected) as e:
            ex.execute(drag_intent(), CancellationToken())
        assert e.value.reason == "paused"
        assert [x[0] for x in low.log] == ["mouse_move"]  # 沒有 down、沒有後續移動
    finally:
        disp.close()
