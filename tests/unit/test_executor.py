import pytest

from limbus_auto.diagnostics.replay import FakeInput, VirtualClock
from limbus_auto.domain.actions import ActionIntent, ActionKind
from limbus_auto.imaging.frame import ClientGeometry
from limbus_auto.runtime.cancellation import CancellationToken
from limbus_auto.runtime.executor import ActionExecutor, ActionRejected
from limbus_auto.runtime.stop_handler import make_stop_handler


class FakeWindow:
    def __init__(self):
        self.version = 1
        self.foreground = True
        self.g = ClientGeometry(100, 200, 1280, 720)

    def geometry(self):
        return self.g

    def geometry_version(self):
        return self.version

    def is_foreground(self):
        return self.foreground


@pytest.fixture
def env():
    win, inp, clock = FakeWindow(), FakeInput(), VirtualClock(10.0)
    return win, inp, clock, ActionExecutor(inp, win, clock), CancellationToken()


def click(version=1, deadline=None):
    return ActionIntent(ActionKind.CLICK, 1, version, point=(960, 540), deadline=deadline)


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


def test_rejects_when_game_not_foreground(env):
    win, inp, _, ex, cancel = env
    win.foreground = False
    with pytest.raises(ActionRejected) as e:
        ex.execute(click(), cancel)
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


def test_stop_handler_latches_and_releases_keys():
    inp, cancel = FakeInput(), CancellationToken()
    make_stop_handler(cancel, inp)()
    assert cancel.cancelled and inp.released == 1
