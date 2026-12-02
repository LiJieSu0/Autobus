import threading

import pytest

from limbus_auto.platform.windows.hotkeys import HotkeyService

TEST_VK = 0x87  # VK_F24：避免與真實 F10 衝突


def make(**kw):
    return HotkeyService(on_stop=lambda: None, hotkey_vk=TEST_VK, **kw)


def test_start_then_stop_cleans_up_threads():
    s = make()
    s.start()
    assert s.started
    assert s.stop() is True
    assert not s.started


def test_double_start_is_rejected():
    s = make()
    s.start()
    try:
        with pytest.raises(RuntimeError):
            s.start()
    finally:
        s.stop()


def test_restart_after_stop_works():
    s = make()
    s.start()
    s.stop()
    s.start()
    assert s.stop() is True


def test_start_fails_and_cleans_up_when_hotkey_already_registered():
    """#5/#10：熱鍵註冊失敗 -> 拒絕啟動並回收（含 hook 執行緒）。"""
    first = make()
    first.start()
    second = make()
    try:
        with pytest.raises(OSError):
            second.start()
        assert not second.started
        assert second._threads == {}
    finally:
        first.stop()


def test_start_times_out_when_a_thread_never_reports_ready():
    class Stuck(HotkeyService):
        def _hook_loop(self):
            self._abort.wait(5)

    s = Stuck(on_stop=lambda: None, hotkey_vk=TEST_VK, ready_timeout=0.2)
    with pytest.raises(OSError, match="ready"):
        s.start()
    assert not s.started and s._threads == {}


def test_stop_when_not_started_is_noop():
    assert make().stop() is True


def test_hook_failure_reported_as_start_failure():
    class NoHooks(HotkeyService):
        def _hook_loop(self):
            self._signal("hooks", "SetWindowsHookEx failed")

    s = NoHooks(on_stop=lambda: None, hotkey_vk=TEST_VK)
    with pytest.raises(OSError, match="hooks"):
        s.start()
    assert not s.started and s._threads == {}
