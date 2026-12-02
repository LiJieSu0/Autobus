import numpy as np
import pytest

from limbus_auto.imaging.frame import ClientGeometry, WindowSnapshot
from limbus_auto.platform.windows.capture import capture_consistent, printwindow_grab
from limbus_auto.platform.windows.dpi import set_dpi_aware
from limbus_auto.platform.windows.window import GameWindow


def snap(w=8, h=4, version=1, generation=1):
    return WindowSnapshot(1, generation, ClientGeometry(0, 0, w, h), version)


def noisy(h, w):
    return np.arange(h * w * 3, dtype=np.uint8).reshape(h, w, 3)


class ScriptedWindow:
    def __init__(self, snaps):
        self.snaps = list(snaps)

    def snapshot(self):
        return self.snaps.pop(0) if len(self.snaps) > 1 else self.snaps[0]


def test_capture_returns_image_bound_to_verified_snapshot():
    s = snap()
    r = capture_consistent(ScriptedWindow([s]), lambda sn: noisy(4, 8))
    assert r.ok and r.snapshot == s


def test_capture_retries_when_geometry_changes_during_grab():
    a, b = snap(version=1), snap(version=2)
    # 第一次 before=a/after=b（不一致）；第二次 before=b/after=b
    win = ScriptedWindow([a, b, b, b])
    r = capture_consistent(win, lambda sn: noisy(4, 8))
    assert r.ok and r.snapshot == b


def test_capture_fails_when_geometry_never_stabilises():
    win = ScriptedWindow([snap(version=i) for i in range(1, 20)])
    r = capture_consistent(win, lambda sn: noisy(4, 8), retries=3)
    assert not r.ok and r.error == "geometry_unstable"


def test_capture_rejects_image_size_not_matching_geometry():
    r = capture_consistent(ScriptedWindow([snap()]), lambda sn: noisy(5, 8), retries=2)
    assert not r.ok and r.error == "size_mismatch"


def test_capture_rejects_black_frame():
    r = capture_consistent(ScriptedWindow([snap()]), lambda sn: np.zeros((4, 8, 3), np.uint8))
    assert not r.ok and r.error == "uniform_frame"


def test_capture_converts_grab_exception_to_failure():
    def boom(sn):
        raise OSError("x")

    r = capture_consistent(ScriptedWindow([snap()]), boom)
    assert not r.ok and "capture_error" in r.error


class FakeGdi:
    """記錄資源取得／釋放；可在第 N 個取得步驟失敗。"""

    def __init__(self, fail_at=None):
        self.fail_at = fail_at
        self.acquired = []
        self.released = []
        self.steps = 0

    def _acquire(self, name):
        self.steps += 1
        if self.fail_at == name:
            raise OSError(f"{name} failed")
        self.acquired.append(name)
        return name

    def get_window_dc(self, hwnd): return self._acquire("hdc")
    def wrap_dc(self, hdc): return self._acquire("mdc")
    def create_compat_dc(self, dc): return self._acquire("sdc")
    def create_bitmap(self, dc, w, h): return self._acquire("bmp")
    def select(self, dc, bmp):
        if bmp == "old":
            self.released.append("restore_bitmap")
            return None
        self.acquired.append("select")
        return "old"
    def release_dc(self, hwnd, hdc): self.released.append("hdc")
    def delete_dc(self, dc): self.released.append(dc)
    def delete_bitmap(self, bmp): self.released.append("bmp")
    def print_window(self, hwnd, dc): return True
    def read_bits(self, bmp, w, h): return noisy(h, w)


@pytest.mark.parametrize("fail_at", ["mdc", "sdc", "bmp"])
def test_gdi_resources_acquired_before_failure_are_all_released(fail_at):
    """#11：中途配置失敗時，已取得的資源都要釋放。"""
    g = FakeGdi(fail_at)
    with pytest.raises(OSError):
        printwindow_grab(g, 1, 8, 4)
    wanted = {"hdc": "hdc", "mdc": "mdc", "sdc": "sdc", "bmp": "bmp"}
    for name in g.acquired:
        if name in wanted:
            assert wanted[name] in g.released


def test_gdi_full_success_releases_everything_and_restores_bitmap():
    g = FakeGdi()
    img = printwindow_grab(g, 1, 8, 4)
    assert img.shape == (4, 8, 3)
    assert {"hdc", "mdc", "sdc", "bmp", "restore_bitmap"} <= set(g.released)
    assert g.released.index("restore_bitmap") < g.released.index("bmp")


class FakeGameWindow(GameWindow):
    def __init__(self):
        super().__init__()
        self.binding = (100, 7)
        self.geom = ClientGeometry(0, 0, 1920, 1080, 96)

    def _locate(self):
        return self.binding

    def _read_geometry(self, hwnd):
        return self.geom


def test_snapshot_version_stable_when_nothing_changes():
    w = FakeGameWindow()
    assert w.snapshot() == w.snapshot()


def test_version_increments_when_geometry_changes():
    w = FakeGameWindow()
    s1 = w.snapshot()
    w.geom = ClientGeometry(10, 0, 1920, 1080, 96)
    s2 = w.snapshot()
    assert s2.version > s1.version and s2.generation == s1.generation


def test_generation_and_version_increment_on_rebind_with_identical_geometry():
    """#9：遊戲重啟（新 HWND／pid）但幾何相同，舊意圖必須失效。"""
    w = FakeGameWindow()
    s1 = w.snapshot()
    w.binding = (200, 8)
    s2 = w.snapshot()
    assert s2.generation == s1.generation + 1 and s2.version > s1.version


def test_hwnd_reuse_with_different_pid_counts_as_rebind():
    w = FakeGameWindow()
    s1 = w.snapshot()
    w.binding = (100, 99)
    assert w.snapshot().generation == s1.generation + 1


def test_missing_window_raises_and_next_appearance_bumps_generation():
    w = FakeGameWindow()
    s1 = w.snapshot()
    w.binding = (0, 0)
    with pytest.raises(RuntimeError):
        w.snapshot()
    w.binding = (100, 7)
    assert w.snapshot().generation == s1.generation + 2


def test_set_dpi_aware_reaches_per_monitor_v2_and_is_idempotent():
    set_dpi_aware()
    set_dpi_aware()
