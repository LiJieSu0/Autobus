"""建立 pywebview 視窗（uv run python -m limbus_auto.gui）。pywebview 延後 import。"""
from __future__ import annotations

from pathlib import Path

from limbus_auto.gui.bridge import Bridge
from limbus_auto.perception.factory import PROJECT_ROOT

WEB_DIR = Path(__file__).parent / "web"


def _session_factory(runs, dry_run, log):
    from limbus_auto.dev_run import MirrorSession
    from limbus_auto.platform.windows.window import GameWindow

    return MirrorSession(GameWindow(), "run_end", dry_run, None, runs, log)


def make_bridge() -> Bridge:
    return Bridge(_session_factory, PROJECT_ROOT / "profiles" / "default.toml", PROJECT_ROOT / "traces")


def main() -> int:
    try:
        import webview
    except ImportError:
        print("缺少 pywebview：請執行 uv add pywebview")
        return 1
    import os

    from limbus_auto.platform.windows.dpi import DpiError, set_dpi_aware

    try:  # DPI 感知必須在任何視窗建立前設定（之後再設會失敗，座標換算就錯）
        set_dpi_aware()
    except DpiError as e:
        print(f"dpi: {e}")
    os.chdir(PROJECT_ROOT)  # Trace／captures 用相對路徑
    bridge = make_bridge()
    window = webview.create_window(
        "limbus-auto — 鏡牢自動化助手",
        str(WEB_DIR / "index.html"),
        js_api=bridge,
        width=1280,
        height=820,
        min_size=(900, 600),
    )

    def on_closing(*_args):
        bridge.shutdown()

    try:
        window.events.closing += on_closing
    except Exception:
        pass
    webview.start()
    bridge.shutdown()
    return 0
