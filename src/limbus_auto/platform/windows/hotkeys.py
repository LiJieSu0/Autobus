from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from typing import Callable

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_NOREMOVE = 0x0000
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


def _declare_win32():
    """完整宣告本模組用到的 Win32 簽章（64 位元下 handle 不可被截成 c_int）。"""
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    u.RegisterHotKey.restype = wintypes.BOOL
    u.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    u.UnregisterHotKey.restype = wintypes.BOOL
    u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    u.GetMessageW.restype = wintypes.BOOL
    u.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                               wintypes.UINT, wintypes.UINT]
    u.PeekMessageW.restype = wintypes.BOOL
    u.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.PostThreadMessageW.restype = wintypes.BOOL
    u.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    u.SetWindowsHookExW.restype = wintypes.HHOOK
    u.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    u.CallNextHookEx.restype = LRESULT
    u.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    u.UnhookWindowsHookEx.restype = wintypes.BOOL
    k.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    k.GetModuleHandleW.restype = wintypes.HMODULE
    k.GetCurrentThreadId.argtypes = []
    k.GetCurrentThreadId.restype = wintypes.DWORD
    return u, k


def _create_message_queue(user32) -> None:
    msg = wintypes.MSG()
    user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_NOREMOVE)


class HotkeyService:
    """F10 緊急停止（RegisterHotKey）＋使用者接管偵測（LL hooks）。各自在獨立執行緒。

    start() 要求兩個執行緒都明確回報成功；任一失敗或逾時 -> 完整清理並拋 OSError。
    生命週期受鎖保護，禁止重複 start。on_stop 在熱鍵執行緒呼叫、on_takeover 在 hook
    執行緒呼叫（必須很快返回）。callback 例外被記錄在 callback_errors，不會殺掉訊息迴圈。"""

    def __init__(
        self,
        on_stop: Callable[[], None],
        on_takeover: Callable[[UserTakeover], None] | None = None,
        takeover_enabled: Callable[[], bool] = lambda: True,
        hotkey_vk: int = VK_F10,
        ready_timeout: float = 2.0,
    ) -> None:
        self._on_stop = on_stop
        self._on_takeover = on_takeover
        self._takeover_enabled = takeover_enabled
        self._vk = hotkey_vk
        self._ready_timeout = ready_timeout
        self._life = threading.Lock()
        self._started = False
        self._threads: dict[str, threading.Thread] = {}
        self._tids: dict[str, int] = {}
        self._ready: dict[str, threading.Event] = {}
        self._errors: dict[str, str] = {}
        self._abort = threading.Event()
        self.last_f10_keydown: float | None = None  # LL hook 看到 F10 的第一時間 (perf_counter)
        self.callback_errors: list[BaseException] = []
        self._hook_procs: list[HOOKPROC] = []

    @property
    def hotkey_thread_id(self) -> int | None:
        return self._tids.get("hotkey")

    @property
    def started(self) -> bool:
        return self._started

    def start(self) -> None:
        with self._life:
            if self._started:
                raise RuntimeError("HotkeyService already started")
            self._abort.clear()
            self._errors.clear()
            self._tids.clear()
            self._ready = {"hotkey": threading.Event(), "hooks": threading.Event()}
            self._threads = {
                "hotkey": threading.Thread(target=self._hotkey_loop, name="f10-hotkey", daemon=True),
                "hooks": threading.Thread(target=self._hook_loop, name="takeover-hooks", daemon=True),
            }
            for t in self._threads.values():
                t.start()
            failure = ""
            for name, ev in self._ready.items():
                if not ev.wait(self._ready_timeout):
                    failure = f"{name} thread did not become ready within {self._ready_timeout}s"
                    break
                if name in self._errors:
                    failure = f"{name}: {self._errors[name]}"
                    break
            if failure:
                alive = self._teardown()
                if alive:
                    failure += f" (threads still alive: {alive})"
                raise OSError(failure)
            self._started = True

    def stop(self) -> bool:
        """停止並回收執行緒。回傳 True 表示全部確認退出；False 則保留參照（仍處於 started）。"""
        with self._life:
            if not self._started:
                return True
            alive = self._teardown()
            if alive:
                return False
            self._started = False
            return True

    def _teardown(self) -> list[str]:
        """通知各執行緒退出並 join；回傳仍存活者。只有確認退出才清除參照。"""
        self._abort.set()
        for ev in self._ready.values():  # 等各執行緒完成初始化（訊息佇列建立後才能投遞 WM_QUIT）
            ev.wait(self._ready_timeout)
        u = ctypes.windll.user32
        for name, tid in list(self._tids.items()):
            if self._threads.get(name) and self._threads[name].is_alive():
                u.PostThreadMessageW(tid, WM_QUIT, 0, 0)
        alive = []
        for name, t in list(self._threads.items()):
            t.join(timeout=2.0)
            if t.is_alive():
                alive.append(name)
        if not alive:
            self._threads.clear()
            self._tids.clear()
        return alive

    def _signal(self, name: str, error: str = "") -> None:
        if error:
            self._errors[name] = error
        self._ready[name].set()

    def _safe(self, fn, *args) -> None:
        try:
            fn(*args)
        except BaseException as e:  # noqa: BLE001
            self.callback_errors.append(e)

    def _hotkey_loop(self) -> None:
        try:
            user32, kernel32 = _declare_win32()
            _create_message_queue(user32)  # 先建立訊息佇列，再公布 tid／ready
            self._tids["hotkey"] = kernel32.GetCurrentThreadId()
            if not user32.RegisterHotKey(None, HOTKEY_ID, 0, self._vk):
                self._signal("hotkey", f"RegisterHotKey(vk=0x{self._vk:X}) failed (already in use?)")
                return
        except BaseException as e:  # noqa: BLE001
            self._signal("hotkey", f"init error: {e}")
            return
        self._signal("hotkey")
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                    self._safe(self._on_stop)
        finally:
            user32.UnregisterHotKey(None, HOTKEY_ID)

    def _hook_loop(self) -> None:
        h_kb = h_ms = None
        user32 = None
        try:
            user32, kernel32 = _declare_win32()
            _create_message_queue(user32)
            self._tids["hooks"] = kernel32.GetCurrentThreadId()

            def emit(source: str) -> None:
                if self._on_takeover and self._takeover_enabled():
                    self._safe(self._on_takeover, UserTakeover(source, time.perf_counter()))

            def kb_proc(n_code, w_param, l_param):
                if n_code >= 0:
                    info = ctypes.cast(l_param, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                    if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                        if info.vkCode == self._vk:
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
            hmod = kernel32.GetModuleHandleW(None)
            h_kb = user32.SetWindowsHookExW(WH_KEYBOARD_LL, kb_cb, hmod, 0)
            if not h_kb:
                self._signal("hooks", f"SetWindowsHookEx(WH_KEYBOARD_LL) failed: {ctypes.get_last_error()}")
                return
            h_ms = user32.SetWindowsHookExW(WH_MOUSE_LL, ms_cb, hmod, 0)
            if not h_ms:
                self._signal("hooks", f"SetWindowsHookEx(WH_MOUSE_LL) failed: {ctypes.get_last_error()}")
                return
        except BaseException as e:  # noqa: BLE001
            self._signal("hooks", f"init error: {e}")
            return
        finally:
            if "hooks" in self._errors and user32 is not None:
                for h in (h_kb, h_ms):
                    if h:
                        user32.UnhookWindowsHookEx(h)
        self._signal("hooks")
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            for h in (h_kb, h_ms):
                if h:
                    user32.UnhookWindowsHookEx(h)
