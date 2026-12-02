from __future__ import annotations

import ctypes
from contextlib import ExitStack
from dataclasses import dataclass
from typing import Callable, Protocol

import numpy as np

from limbus_auto.imaging.frame import WindowSnapshot
from limbus_auto.runtime.ports import WindowPort


@dataclass(frozen=True)
class CaptureResult:
    ok: bool
    image: np.ndarray | None = None  # BGR
    error: str = ""
    snapshot: WindowSnapshot | None = None  # 截圖前後核對一致的視窗快照


class CapturePort(Protocol):
    def capture(self) -> CaptureResult: ...


def validate_image(img: np.ndarray | None) -> str:
    """回傳空字串表示正常；否則為失敗原因（黑幀／全同色）。"""
    if img is None or img.size == 0:
        return "empty"
    if img.max() == img.min():
        return "uniform_frame"
    return ""


def capture_consistent(
    window: WindowPort,
    grab: Callable[[WindowSnapshot], np.ndarray],
    retries: int = 3,
) -> CaptureResult:
    """截圖前後各取一次視窗快照，不一致或尺寸不符就丟棄重截；成功時影像與快照綁定。"""
    last_error = "geometry_unstable"
    for _ in range(max(1, retries)):
        try:
            before = window.snapshot()
            img = grab(before)
            after = window.snapshot()
        except Exception as e:  # noqa: BLE001 - 轉成結構化失敗
            return CaptureResult(False, None, f"capture_error: {e}")
        if before != after:
            last_error = "geometry_unstable"
            continue
        g = before.geometry
        if img is None or img.ndim != 3 or img.shape[:2] != (g.height, g.width):
            last_error = "size_mismatch"
            continue
        err = validate_image(img)
        if err:
            return CaptureResult(False, None, err)
        return CaptureResult(True, img, "", before)
    return CaptureResult(False, None, last_error)


class Win32Gdi:
    """GDI 操作的薄封裝（可在測試中以假物件取代）。"""

    def get_window_dc(self, hwnd):
        import win32gui
        return win32gui.GetWindowDC(hwnd)

    def release_dc(self, hwnd, hdc) -> None:
        import win32gui
        win32gui.ReleaseDC(hwnd, hdc)

    def wrap_dc(self, hdc):
        import win32ui
        return win32ui.CreateDCFromHandle(hdc)

    def create_compat_dc(self, dc):
        return dc.CreateCompatibleDC()

    def delete_dc(self, dc) -> None:
        dc.DeleteDC()

    def create_bitmap(self, dc, w: int, h: int):
        import win32ui
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(dc, w, h)
        return bmp

    def delete_bitmap(self, bmp) -> None:
        import win32gui
        win32gui.DeleteObject(bmp.GetHandle())

    def select(self, dc, bmp):
        return dc.SelectObject(bmp)

    def print_window(self, hwnd, dc) -> bool:
        f = ctypes.windll.user32.PrintWindow
        return bool(f(hwnd, dc.GetSafeHdc(), 3))

    def read_bits(self, bmp, w: int, h: int) -> np.ndarray:
        bits = bmp.GetBitmapBits(True)
        return np.frombuffer(bits, dtype=np.uint8).reshape(h, w, 4)[:, :, :3].copy()


def printwindow_grab(gdi, hwnd: int, w: int, h: int) -> np.ndarray:
    """每取得一項資源就立即登記清理（ExitStack）；還原原 bitmap 再刪除自建物件。"""
    if w <= 0 or h <= 0:
        raise ValueError("empty_client")
    with ExitStack() as stack:
        hdc = gdi.get_window_dc(hwnd)
        stack.callback(gdi.release_dc, hwnd, hdc)
        mdc = gdi.wrap_dc(hdc)
        stack.callback(gdi.delete_dc, mdc)
        sdc = gdi.create_compat_dc(mdc)
        stack.callback(gdi.delete_dc, sdc)
        bmp = gdi.create_bitmap(mdc, w, h)
        stack.callback(gdi.delete_bitmap, bmp)
        old = gdi.select(sdc, bmp)
        stack.callback(gdi.select, sdc, old)  # 先於 delete_bitmap 執行（LIFO）
        if not gdi.print_window(hwnd, sdc):
            raise OSError("printwindow_failed")
        return gdi.read_bits(bmp, w, h)


class PrintWindowCapture:
    """預設後端：PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT)。"""

    def __init__(self, window, gdi: Win32Gdi | None = None) -> None:
        self._window = window
        self._gdi = gdi or Win32Gdi()

    def capture(self) -> CaptureResult:
        def grab(snap: WindowSnapshot) -> np.ndarray:
            g = snap.geometry
            return printwindow_grab(self._gdi, snap.hwnd, g.width, g.height)

        return capture_consistent(self._window, grab)


class MssCapture:
    """備援後端：mss 截螢幕上的客戶區（被遮擋時會截到別的視窗）。"""

    def __init__(self, window) -> None:
        self._window = window

    def capture(self) -> CaptureResult:
        import mss

        def grab(snap: WindowSnapshot) -> np.ndarray:
            g = snap.geometry
            region = {"left": g.left, "top": g.top, "width": g.width, "height": g.height}
            with mss.mss() as m:
                return np.array(m.grab(region))[:, :, :3].copy()

        return capture_consistent(self._window, grab)
