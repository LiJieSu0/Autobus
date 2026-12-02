from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_USER = 0x0400
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
VK_F10 = 0x79
LLKHF_INJECTED = 0x10
LLMHF_INJECTED = 0x01
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
HOTKEY_ID = 0x4C31

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT), ("mouseData", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t),
    ]


@dataclass(frozen=True)
class UserTakeover:
    """真人輸入事件；由 runtime 轉成暫停。"""

    source: str  # "mouse" | "keyboard"
    at: float  # perf_counter


def is_injected_mouse(flags: int) -> bool:
    return bool(flags & LLMHF_INJECTED)


def is_injected_key(flags: int) -> bool:
    return bool(flags & LLKHF_INJECTED)


class HotkeyService:
    """F10 緊急停止（RegisterHotKey）＋使用者接管偵測（LL hooks）。各自在獨立執行緒。

    on_stop 在觸發當下於熱鍵執行緒呼叫（先鎖存 cancel 並釋放持有鍵）。
    on_takeover 在 hook 執行緒呼叫，必須很快返回（只丟事件）。
    """

    def __init__(
        self,
        on_stop: Callable[[], None],
        on_takeover: Callable[[UserTakeover], None] | None = None,
        takeover_enabled: Callable[[], bool] = lambda: True,
    ) -> None:
        self._on_stop = on_stop
        self._on_takeover = on_takeover
        self._takeover_enabled = takeover_enabled
        self._threads: list[threading.Thread] = []
        self._tids: list[int] = []
        self._ready = [threading.Event(), threading.Event()]
        self.last_f10_keydown: float | None = None  # perf_counter，LL hook 看到的第一時間
        self.hotkey_error: str = ""
        self._hook_procs: list[HOOKPROC] = []

    def start(self) -> None:
        t1 = threading.Thread(target=self._hotkey_loop, name="f10-hotkey", daemon=True)
        t1.start()
        self._threads.append(t1)
        t2 = threading.Thread(target=self._hook_loop, name="takeover-hooks", daemon=True)
        t2.start()
        self._threads.append(t2)
        for ev in self._ready:
            ev.wait(2.0)
        if self.hotkey_error:
            raise OSError(self.hotkey_error)

    def stop(self) -> None:
        for tid in self._tids:
            ctypes.windll.user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
        for t in self._threads:
            t.join(timeout=2.0)
        self._threads.clear()
        self._tids.clear()

    def _hotkey_loop(self) -> None:
        user32 = ctypes.windll.user32
        self._tids.append(ctypes.windll.kernel32.GetCurrentThreadId())
        if not user32.RegisterHotKey(None, HOTKEY_ID, 0, VK_F10):
            self.hotkey_error = "RegisterHotKey(F10) failed (already in use?)"
            self._ready[0].set()
            return
        self._ready[0].set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    self._on_stop()
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)

    def _hook_loop(self) -> None:
        user32 = ctypes.windll.user32
        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD,
        ]
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.CallNextHookEx.argtypes = [
            wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
        ]
        user32.CallNextHookEx.restype = LRESULT
        self._tids.append(ctypes.windll.kernel32.GetCurrentThreadId())

        def emit(source: str) -> None:
            if self._on_takeover and self._takeover_enabled():
                self._on_takeover(UserTakeover(source, time.perf_counter()))

        def kb_proc(n_code, w_param, l_param):
            if n_code >= 0:
                info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    if info.vkCode == VK_F10:
                        self.last_f10_keydown = time.perf_counter()
                    elif not is_injected_key(info.flags):
                        emit("keyboard")
            return user32.CallNextHookEx(None, n_code, w_param, l_param)

        def ms_proc(n_code, w_param, l_param):
            if n_code >= 0:
                info = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if not is_injected_mouse(info.flags):
                    emit("mouse")
            return user32.CallNextHookEx(None, n_code, w_param, l_param)

        kb_cb, ms_cb = HOOKPROC(kb_proc), HOOKPROC(ms_proc)
        self._hook_procs = [kb_cb, ms_cb]  # 保持參照避免被 GC
        hmod = ctypes.windll.kernel32.GetModuleHandleW(None)
        h_kb = user32.SetWindowsHookExW(WH_KEYBOARD_LL, kb_cb, hmod, 0)
        h_ms = user32.SetWindowsHookExW(WH_MOUSE_LL, ms_cb, hmod, 0)
        self._ready[1].set()
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            if h_kb:
                user32.UnhookWindowsHookEx(h_kb)
            if h_ms:
                user32.UnhookWindowsHookEx(h_ms)
