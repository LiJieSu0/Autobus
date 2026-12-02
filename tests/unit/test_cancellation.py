import threading
import time

from limbus_auto.runtime.cancellation import CancellationToken


def test_wait_times_out_when_not_cancelled():
    assert CancellationToken().wait(0.01) is False


def test_wait_returns_immediately_when_cancelled_midway():
    t = CancellationToken()
    threading.Timer(0.05, t.cancel, args=("F10",)).start()
    start = time.perf_counter()
    assert t.wait(5.0) is True
    assert time.perf_counter() - start < 0.5


def test_cancel_is_latched_and_keeps_first_reason():
    t = CancellationToken()
    t.cancel("a")
    t.cancel("b")
    assert t.cancelled and t.reason == "a"
    assert t.wait(0) is True
