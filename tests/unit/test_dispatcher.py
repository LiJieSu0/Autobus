import threading
import time

import pytest

from limbus_auto.runtime.dispatcher import InputDispatcher, InputStopped


class FakeLow:
    def __init__(self):
        self.log = []
        self.fail = set()  # 例如 {"key_up"}
        self.fail_times = {}
        self.block = {}  # op -> (entered_event, release_event)

    def _op(self, name, *args):
        if name in self.block:
            entered, release = self.block[name]
            entered.set()
            release.wait(5)
        if self.fail_times.get(name, 0) > 0:
            self.fail_times[name] -= 1
            raise OSError(f"{name} failed")
        if name in self.fail:
            raise OSError(f"{name} failed")
        self.log.append((name,) + args)

    def mouse_move(self, pt): self._op("mouse_move", pt)
    def mouse_down(self): self._op("mouse_down")
    def mouse_up(self): self._op("mouse_up")
    def key_down(self, k): self._op("key_down", k)
    def key_up(self, k): self._op("key_up", k)


@pytest.fixture
def disp():
    low = FakeLow()
    d = InputDispatcher(low)
    yield d, low
    d.close()


def test_click_sends_move_down_up_in_order(disp):
    d, low = disp
    d.click((5, 6))
    assert low.log == [("mouse_move", (5, 6)), ("mouse_down",), ("mouse_up",)]
    assert d.held == frozenset()


def test_press_key_sends_down_then_up(disp):
    d, low = disp
    d.press_key("p")
    assert low.log == [("key_down", "p"), ("key_up", "p")]


def test_commands_are_sent_by_single_dispatch_thread(disp):
    d, low = disp
    names = set()
    orig = low._op

    def spy(name, *a):
        names.add(threading.current_thread().name)
        orig(name, *a)

    low._op = spy
    ts = [threading.Thread(target=d.press_key, args=("p",)) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert names == {"input-dispatcher"}


def test_halt_rejects_new_input(disp):
    d, low = disp
    d.halt()
    with pytest.raises(InputStopped):
        d.press_key("p")
    with pytest.raises(InputStopped):
        d.click((1, 1))
    assert low.log == []


def test_no_down_or_move_is_sent_after_halt_returns(disp):
    """#1：不論排隊順序，halt 返回之後不得再有 move／down（只允許 up）。"""
    d, low = disp
    stop_flag = threading.Event()

    def worker():
        while not stop_flag.is_set():
            try:
                d.press_key("p")
                d.move((1, 1))
            except InputStopped:
                return

    ts = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in ts]
    time.sleep(0.05)
    assert d.halt() == ()
    n_after_halt = len(low.log)
    stop_flag.set()
    [t.join(3) for t in ts]
    new = low.log[n_after_halt:]
    assert all(op[0] in ("key_up", "mouse_up") for op in new)
    assert d.held == frozenset()


def test_pending_command_blocked_behind_in_flight_send_never_downs_after_halt(disp):
    d, low = disp
    entered, release = threading.Event(), threading.Event()
    low.block["mouse_move"] = (entered, release)
    first = threading.Thread(target=lambda: d.move((1, 1)))
    first.start()
    assert entered.wait(2)
    t2 = threading.Thread(target=lambda: _swallow(d.press_key, "p"))
    t2.start()
    halted = {}

    def do_halt():
        d.halt()
        halted["n"] = len(low.log)

    h = threading.Thread(target=do_halt)
    h.start()
    time.sleep(0.2)
    release.set()
    for t in (first, t2, h):
        t.join(3)
    after = low.log[halted["n"]:]
    assert all(op[0] in ("key_up", "mouse_up") for op in after)


def _swallow(fn, *a):
    try:
        fn(*a)
    except InputStopped:
        pass


def test_guard_runs_after_acquiring_dispatch_and_can_abort(disp):
    d, low = disp

    def guard():
        raise RuntimeError("nope")

    with pytest.raises(RuntimeError):
        d.press_key("p", guard=guard)
    assert low.log == [] and d.held == frozenset()


def test_key_up_failure_retries_once_then_keeps_held_state(disp):
    """#2：up 失敗不得遺失持有狀態。"""
    d, low = disp
    low.fail.add("key_up")
    with pytest.raises(OSError):
        d.press_key("p")
    assert d.held == frozenset({"p"})
    low.fail.clear()
    assert d.release_all() == ()
    assert d.held == frozenset()
    assert low.log[-1] == ("key_up", "p")


def test_key_up_single_transient_failure_is_retried(disp):
    d, low = disp
    low.fail_times["key_up"] = 1
    d.press_key("p")
    assert d.held == frozenset()


def test_release_failure_is_reported_and_state_kept(disp):
    d, low = disp
    low.fail.add("key_up")
    with pytest.raises(OSError):
        d.press_key("enter")
    assert d.halt() == ("enter",)
    assert d.held == frozenset({"enter"})
    low.fail.clear()
    assert d.release_all() == ()


def test_halt_during_click_still_allows_mouse_up(disp):
    """#1：停止後只允許 up——按下去的滑鼠鍵一定要放開。"""
    d, low = disp
    entered, release = threading.Event(), threading.Event()
    low.block["mouse_down"] = (entered, release)
    t = threading.Thread(target=d.click, args=((1, 1),))
    t.start()
    assert entered.wait(2)
    h = threading.Thread(target=d.halt)
    h.start()
    time.sleep(0.3)
    release.set()
    t.join(3)
    h.join(3)
    assert low.log[-1] == ("mouse_up",)
    assert d.held == frozenset()


def test_release_all_does_not_latch_stop(disp):
    d, low = disp
    d.release_all()
    d.press_key("p")
    assert ("key_down", "p") in low.log


def test_unsupported_key_error_does_not_leave_phantom_held_state(disp):
    d, low = disp

    def bad(k):
        raise ValueError("unsupported")

    low.key_down = bad
    with pytest.raises(ValueError):
        d.press_key("zzz")
    assert d.held == frozenset()
    assert d.halt() == ()


def test_drag_presses_at_start_moves_in_steps_and_releases_at_end(disp):
    d, low = disp
    d.drag((0, 0), (0, 200), 0.05)
    names = [e[0] for e in low.log]
    assert names[:2] == ["mouse_move", "mouse_down"] and names[-1] == "mouse_up"
    moves = [e[1] for e in low.log if e[0] == "mouse_move"]
    assert moves[0] == (0, 0) and moves[-1] == (0, 200) and len(moves) >= 15
    assert [m[1] for m in moves] == sorted(m[1] for m in moves)
    assert d.held == frozenset()


def test_drag_halted_midway_releases_left_button_and_stops_moving(disp):
    d, low = disp
    entered, release = threading.Event(), threading.Event()
    result = {}

    def run():
        try:
            d.drag((0, 0), (0, 400), 0.4)
        except InputStopped:
            result["stopped"] = True

    t = threading.Thread(target=run)
    t.start()
    time.sleep(0.1)  # 拖曳進行中
    d.halt()
    t.join(3)
    assert result.get("stopped") is True
    assert low.log[-1] == ("mouse_up",) and low.log.count(("mouse_up",)) == 1
    assert d.held == frozenset()
    n = len(low.log)
    time.sleep(0.1)
    assert len(low.log) == n  # halt 之後不再有任何事件


def test_drag_after_halt_sends_nothing(disp):
    d, low = disp
    d.halt()
    with pytest.raises(InputStopped):
        d.drag((0, 0), (0, 10), 0.05)
    assert low.log == []


def test_drag_aborts_when_guard_fails_midway_and_releases(disp):
    # Codex 審查 #3：拖曳途中失去前景／視窗移動 → 每段 guard 都核驗，失敗就停並放開左鍵
    d, low = disp
    calls = {"n": 0}

    def guard():
        calls["n"] += 1
        if calls["n"] > 4:
            raise RuntimeError("lost foreground")

    with pytest.raises(RuntimeError):
        d.drag((0, 0), (100, 0), 0.0, guard=guard)
    moves = [e for e in low.log if e[0] == "mouse_move"]
    assert len(moves) == 3  # 起點 + 2 段後中止
    assert low.log[-1] == ("mouse_up",) and d.held == frozenset()


def test_click_down_failure_still_sends_up(disp):
    # Codex 審查 #6：down 可能部分成功後拋例外 → 仍送 up，不留按住狀態
    d, low = disp
    low.fail_times["mouse_down"] = 1
    with pytest.raises(OSError):
        d.click((1, 2))
    assert low.log[-1] == ("mouse_up",) and d.held == frozenset()
