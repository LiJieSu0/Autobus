from __future__ import annotations

import ctypes
import threading
from ctypes import wintypes

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008
MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

# 鍵盤用 scan code（Set 1）
SCAN_CODES = {"p": 0x19, "enter": 0x1C}

ULONG_PTR = ctypes.c_size_t


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def normalize_abs(screen_pt: tuple[int, int], vx: int, vy: int, vw: int, vh: int) -> tuple[int, int]:
    """螢幕座標 -> MOUSEEVENTF_ABSOLUTE 的 0..65535（虛擬桌面）。純函式，可測。"""
    nx = round((screen_pt[0] - vx) * 65535 / max(1, vw - 1))
    ny = round((screen_pt[1] - vy) * 65535 / max(1, vh - 1))
    return max(0, min(65535, nx)), max(0, min(65535, ny))


class SendInputBackend:
    """唯一前景輸入後端。追蹤本工具持有的鍵／滑鼠鍵，可全部釋放。"""

    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32
        self._user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
        self._user32.SendInput.restype = wintypes.UINT
        self._lock = threading.RLock()
        self._held_keys: set[str] = set()
        self._left_down = False

    @property
    def held(self) -> frozenset[str]:
        with self._lock:
            return frozenset(self._held_keys) | ({"mouse_left"} if self._left_down else set())

    def _send(self, *inputs: INPUT) -> None:
        arr = (INPUT * len(inputs))(*inputs)
        sent = self._user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))
        if sent != len(inputs):
            raise OSError(f"SendInput sent {sent}/{len(inputs)}")

    def _mouse(self, flags: int, abs_pt: tuple[int, int] = (0, 0)) -> INPUT:
        i = INPUT(type=INPUT_MOUSE)
        i.mi = MOUSEINPUT(abs_pt[0], abs_pt[1], 0, flags, 0, 0)
        return i

    def _key(self, key: str, up: bool) -> INPUT:
        scan = SCAN_CODES.get(key)
        if scan is None:
            raise ValueError(f"unsupported key: {key!r}")
        flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if up else 0)
        i = INPUT(type=INPUT_KEYBOARD)
        i.ki = KEYBDINPUT(0, scan, flags, 0, 0)
        return i

    def _abs(self, screen_pt: tuple[int, int]) -> tuple[int, int]:
        u = self._user32
        return normalize_abs(
            screen_pt,
            u.GetSystemMetrics(SM_XVIRTUALSCREEN), u.GetSystemMetrics(SM_YVIRTUALSCREEN),
            u.GetSystemMetrics(SM_CXVIRTUALSCREEN), u.GetSystemMetrics(SM_CYVIRTUALSCREEN),
        )

    def _move_flags(self) -> int:
        return MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK

    def move(self, screen_pt: tuple[int, int]) -> None:
        with self._lock:
            self._send(self._mouse(self._move_flags(), self._abs(screen_pt)))

    def click(self, screen_pt: tuple[int, int]) -> None:
        with self._lock:
            self._send(self._mouse(self._move_flags(), self._abs(screen_pt)))
            self._left_down = True
            self._send(self._mouse(MOUSEEVENTF_LEFTDOWN))
            self._send(self._mouse(MOUSEEVENTF_LEFTUP))
            self._left_down = False

    def press_key(self, key: str) -> None:
        with self._lock:
            self._held_keys.add(key)
            try:
                self._send(self._key(key, up=False))
                self._send(self._key(key, up=True))
            finally:
                self._held_keys.discard(key)

    def release_all(self) -> None:
        """釋放本工具持有的所有鍵與滑鼠鍵。不拿鎖等待太久，避免阻塞停止。"""
        got = self._lock.acquire(timeout=0.05)
        try:
            for key in list(self._held_keys):
                try:
                    self._send(self._key(key, up=True))
                except OSError:
                    pass
                self._held_keys.discard(key)
            if self._left_down:
                try:
                    self._send(self._mouse(MOUSEEVENTF_LEFTUP))
                except OSError:
                    pass
                self._left_down = False
        finally:
            if got:
                self._lock.release()
