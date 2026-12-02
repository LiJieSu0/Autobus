import ctypes
from ctypes import wintypes

DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4


class DpiError(RuntimeError):
    pass


def set_dpi_aware() -> None:
    """設定 Per-monitor v2 並驗證實際結果；達不到 PMv2 就拋 DpiError（座標不可信）。
    程式啟動時、任何視窗／截圖操作之前呼叫。已是 PMv2 時重複呼叫無害。"""
    user32 = ctypes.windll.user32
    ctx = ctypes.c_void_p(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 & ((1 << (8 * ctypes.sizeof(ctypes.c_void_p))) - 1))
    user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
    user32.GetThreadDpiAwarenessContext.argtypes = []
    user32.GetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.AreDpiAwarenessContextsEqual.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    user32.AreDpiAwarenessContextsEqual.restype = wintypes.BOOL
    user32.SetProcessDpiAwarenessContext(ctx)  # 失敗（已設定過）時以實際狀態為準
    current = user32.GetThreadDpiAwarenessContext()
    if not user32.AreDpiAwarenessContextsEqual(current, ctx):
        raise DpiError("process is not Per-Monitor-v2 DPI aware")
