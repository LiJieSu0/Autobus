from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from dataclasses import dataclass

import win32api
import win32con
import win32gui
import win32process

from limbus_auto.imaging.frame import ClientGeometry, WindowSnapshot

GAME_TITLE = "LimbusCompany"
GAME_CLASS = "UnityWndClass"
MIN_WIDTH = 1280
ASPECT = 16 / 9
ASPECT_TOLERANCE = 0.005  # +-0.5%


@dataclass(frozen=True)
class SupportResult:
    ok: bool
    issues: tuple[str, ...]  # minimized | too_narrow | not_16_9 | no_window
    width: int = 0
    height: int = 0
    aspect: float = 0.0


def check_supported(width: int, height: int, minimized: bool = False) -> SupportResult:
    """純函式：16:9（容許 0.5%）、寬 >= 1280、未最小化。"""
    issues: list[str] = []
    if minimized:
        issues.append("minimized")
    aspect = width / height if height > 0 else 0.0
    if minimized and (width <= 0 or height <= 0):
        return SupportResult(False, tuple(issues), width, height, aspect)
    if width < MIN_WIDTH:
        issues.append("too_narrow")
    if height <= 0 or abs(aspect / ASPECT - 1) > ASPECT_TOLERANCE:
        issues.append("not_16_9")
    return SupportResult(not issues, tuple(issues), width, height, aspect)


@dataclass(frozen=True)
class FitPlan:
    client_w: int
    client_h: int
    shrunk: bool  # 因工作區限制而縮小


def plan_fit(
    client_w: int,
    client_h: int,
    nc_w: int,
    nc_h: int,
    work_w: int,
    work_h: int,
    keep: str = "width",
) -> FitPlan:
    """純函式：算出 16:9 客戶區尺寸。nc_* 為外框額外尺寸；work_* 為工作區可用尺寸。"""
    if keep not in ("width", "height"):
        raise ValueError(f"keep must be 'width' or 'height', got {keep!r}")
    w = client_w if keep == "width" else round(client_h * 16 / 9)
    max_w = min(work_w - nc_w, (work_h - nc_h) * 16 // 9)
    shrunk = w > max_w
    if shrunk:
        w = max_w // 16 * 16  # 16 的倍數，高度恰為整數
    h = round(w * 9 / 16)
    return FitPlan(w, h, shrunk)


def _find_hwnd() -> int:
    hwnd = win32gui.FindWindow(GAME_CLASS, GAME_TITLE)
    return hwnd if hwnd and win32gui.IsWindow(hwnd) else 0


def _pid_of(hwnd: int) -> int:
    if not hwnd:
        return 0
    return win32process.GetWindowThreadProcessId(hwnd)[1]


def _dpi_for_window(hwnd: int) -> int:
    try:
        f = ctypes.windll.user32.GetDpiForWindow
        f.argtypes = [wintypes.HWND]
        f.restype = wintypes.UINT
        return int(f(hwnd)) or 96
    except (OSError, AttributeError):
        return 96


def _nonclient_extra(hwnd: int, cw: int, ch: int, dpi: int) -> tuple[int, int]:
    style = win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE)
    ex_style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
    rect = wintypes.RECT(0, 0, cw, ch)
    f = ctypes.windll.user32.AdjustWindowRectExForDpi
    f.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD, wintypes.BOOL,
                  wintypes.DWORD, wintypes.UINT]
    f.restype = wintypes.BOOL
    if not f(ctypes.byref(rect), style & 0xFFFFFFFF, False, ex_style & 0xFFFFFFFF, dpi):
        raise OSError("AdjustWindowRectExForDpi failed")
    return (rect.right - rect.left) - cw, (rect.bottom - rect.top) - ch


class GameWindow:
    """遊戲視窗；同時作為 runtime 的 WindowPort。

    - version：幾何或綁定變化時單調遞增
    - generation：重新綁定（換 HWND／換行程／視窗消失後重現）時遞增
    每次 snapshot() 都重新定位視窗（含 pid），HWND 重用也能被偵測。"""

    def __init__(self) -> None:
        self.hwnd = 0
        self._binding: tuple[int, int] | None = None
        self._last: ClientGeometry | None = None
        self._version = 0
        self._generation = 0

    # 可在測試中覆寫
    def _locate(self) -> tuple[int, int]:
        hwnd = _find_hwnd()
        return hwnd, _pid_of(hwnd)

    def _read_geometry(self, hwnd: int) -> ClientGeometry:
        left, top, right, bottom = win32gui.GetClientRect(hwnd)
        x, y = win32gui.ClientToScreen(hwnd, (0, 0))
        return ClientGeometry(x, y, right - left, bottom - top, _dpi_for_window(hwnd))

    def find(self) -> int:
        binding = self._locate()
        if binding != self._binding:
            self._binding = binding
            self._generation += 1
            self._version += 1
            self._last = None
        self.hwnd = binding[0]
        return self.hwnd

    def is_minimized(self) -> bool:
        return bool(self.hwnd) and bool(win32gui.IsIconic(self.hwnd))

    def snapshot(self) -> WindowSnapshot:
        if not self.find():
            raise RuntimeError("game window not found")
        g = self._read_geometry(self.hwnd)
        if g != self._last:
            self._last = g
            self._version += 1
        return WindowSnapshot(self.hwnd, self._generation, g, self._version)

    def geometry(self) -> ClientGeometry:
        return self.snapshot().geometry

    def geometry_version(self) -> int:
        return self.snapshot().version

    def is_foreground(self) -> bool:
        return bool(self.hwnd) and win32gui.GetForegroundWindow() == self.hwnd

    def bring_to_foreground(self, attempts: int = 3) -> bool:
        """把遊戲帶到前景（還原最小化 → 送一次 Alt 解除前景鎖 → SetForegroundWindow）。"""
        if not self.find():
            return False
        if self.is_foreground():
            return True
        if self.is_minimized():
            win32gui.ShowWindow(self.hwnd, win32con.SW_RESTORE)
        # 切換要一點時間才生效，GUI（WebView2）在前景時第一次常被擋：最多試 3 次，每次等到 1 秒
        for _ in range(max(1, attempts)):
            try:
                win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
                win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
                win32gui.BringWindowToTop(self.hwnd)
                win32gui.SetForegroundWindow(self.hwnd)
            except Exception:  # pywintypes.error：被前景鎖擋下；由呼叫端用 is_foreground 判斷
                pass
            for _ in range(10):
                if self.is_foreground():
                    return True
                time.sleep(0.1)
        return self.is_foreground()

    def check_supported(self) -> SupportResult:
        if not self.find():
            return SupportResult(False, ("no_window",))
        minimized = self.is_minimized()
        g = self.snapshot().geometry
        return check_supported(g.width, g.height, minimized)

    def fit_to_16_9(self, keep: str = "width") -> FitPlan:
        """把客戶區調成 16:9（保持寬度）。會改變遊戲視窗大小。"""
        if not self.find():
            raise RuntimeError("game window not found")
        if self.is_minimized():
            raise RuntimeError("window is minimized")
        g = self.snapshot().geometry
        nc_w, nc_h = _nonclient_extra(self.hwnd, g.width, g.height, g.dpi)
        mon = win32api.MonitorFromWindow(self.hwnd, win32con.MONITOR_DEFAULTTONEAREST)
        wl, wt, wr, wb = win32api.GetMonitorInfo(mon)["Work"]
        plan = plan_fit(g.width, g.height, nc_w, nc_h, wr - wl, wb - wt, keep)
        outer_l, outer_t, _, _ = win32gui.GetWindowRect(self.hwnd)
        outer_w, outer_h = plan.client_w + nc_w, plan.client_h + nc_h
        left = min(max(outer_l, wl), wr - outer_w)
        top = min(max(outer_t, wt), wb - outer_h)
        win32gui.SetWindowPos(
            self.hwnd, 0, left, top, outer_w, outer_h,
            win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE,
        )
        self.snapshot()
        return plan
