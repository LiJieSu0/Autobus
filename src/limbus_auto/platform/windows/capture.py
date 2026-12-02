from __future__ import annotations

import ctypes
from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class CaptureResult:
    ok: bool
    image: np.ndarray | None = None  # BGR
    error: str = ""


class CapturePort(Protocol):
    def capture(self) -> CaptureResult: ...


def validate_image(img: np.ndarray | None) -> str:
    """回傳空字串表示正常；否則為失敗原因（黑幀／全同色）。"""
    if img is None or img.size == 0:
        return "empty"
    if img.max() == img.min():
        return "uniform_frame"
    return ""


def _checked(img: np.ndarray) -> CaptureResult:
    err = validate_image(img)
    return CaptureResult(False, None, err) if err else CaptureResult(True, img)


class PrintWindowCapture:
    """預設後端：PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT)。"""

    def __init__(self, window) -> None:
        self._window = window

    def capture(self) -> CaptureResult:
        import win32gui
        import win32ui

        try:
            hwnd = self._window.hwnd
            g = self._window.geometry()
            w, h = g.width, g.height
            if w <= 0 or h <= 0:
                return CaptureResult(False, None, "empty_client")
            hdc = win32gui.GetWindowDC(hwnd)
            mdc = win32ui.CreateDCFromHandle(hdc)
            sdc = mdc.CreateCompatibleDC()
            bmp = win32ui.CreateBitmap()
            try:
                bmp.CreateCompatibleBitmap(mdc, w, h)
                sdc.SelectObject(bmp)
                ok = ctypes.windll.user32.PrintWindow(hwnd, sdc.GetSafeHdc(), 3)
                if not ok:
                    return CaptureResult(False, None, "printwindow_failed")
                bits = bmp.GetBitmapBits(True)
                img = np.frombuffer(bits, dtype=np.uint8).reshape(h, w, 4)[:, :, :3].copy()
            finally:
                win32gui.DeleteObject(bmp.GetHandle())
                sdc.DeleteDC()
                mdc.DeleteDC()
                win32gui.ReleaseDC(hwnd, hdc)
        except Exception as e:  # noqa: BLE001 - 轉成結構化失敗
            return CaptureResult(False, None, f"printwindow_error: {e}")
        return _checked(img)


class MssCapture:
    """備援後端：mss 截螢幕上的客戶區（被遮擋時會截到別的視窗）。"""

    def __init__(self, window) -> None:
        self._window = window

    def capture(self) -> CaptureResult:
        import mss

        try:
            g = self._window.geometry()
            region = {"left": g.left, "top": g.top, "width": g.width, "height": g.height}
            with mss.mss() as m:
                img = np.array(m.grab(region))[:, :, :3].copy()
        except Exception as e:  # noqa: BLE001
            return CaptureResult(False, None, f"mss_error: {e}")
        return _checked(img)
