import ctypes


def set_dpi_aware() -> None:
    """Per-monitor v2；程式啟動時呼叫一次。已設定過時忽略錯誤。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (OSError, AttributeError):
        pass
