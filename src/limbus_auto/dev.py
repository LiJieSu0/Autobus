"""開發用 CLI：python -m limbus_auto.dev {smoke|fit|stoptest|detect|watch|run}。

除 run（不加 --dry-run 才會真的送輸入）外，只會截圖、調視窗、移動滑鼠；不會點擊、不會按鍵送進遊戲。
detect <png|--live>：辨識場景並畫框存 captures/detect.png；watch：只截圖＋辨識，存到 captures/watch_<時間>/。
"""
from __future__ import annotations

import argparse
import ctypes
import math
import time
from pathlib import Path

import cv2

from limbus_auto.domain.actions import ActionIntent, ActionKind
from limbus_auto.imaging.frame import Frame
from limbus_auto.platform.windows.capture import MssCapture, PrintWindowCapture
from limbus_auto.platform.windows.dpi import DpiError, set_dpi_aware
from limbus_auto.platform.windows.hotkeys import HOTKEY_ID, WM_HOTKEY, HotkeyService
from limbus_auto.platform.windows.input import SendInputBackend
from limbus_auto.platform.windows.window import GameWindow
from limbus_auto.runtime.cancellation import CancellationToken
from limbus_auto.runtime.dispatcher import InputDispatcher
from limbus_auto.runtime.executor import ActionExecutor, ActionRejected
from limbus_auto.runtime.stop_handler import make_stop_handler

CAPTURES = Path("captures")


def smoke(win: GameWindow) -> int:
    res = win.check_supported()
    print(f"hwnd={win.hwnd} supported={res.ok} issues={list(res.issues)} "
          f"size={res.width}x{res.height} aspect={res.aspect:.4f}")
    if not win.hwnd:
        return 1
    snap = win.snapshot()
    g = snap.geometry
    print(f"geometry left={g.left} top={g.top} {g.width}x{g.height} dpi={g.dpi} "
          f"version={snap.version} generation={snap.generation} foreground={win.is_foreground()}")
    cap = PrintWindowCapture(win).capture()
    backend = "printwindow"
    if not cap.ok:
        print(f"printwindow failed: {cap.error}; fallback mss")
        cap = MssCapture(win).capture()
        backend = "mss"
    if not cap.ok:
        print(f"capture failed: {cap.error}")
        return 1
    frame = Frame(1, time.monotonic(), cap.snapshot, cap.image)
    CAPTURES.mkdir(exist_ok=True)
    cv2.imwrite(str(CAPTURES / "smoke_raw.png"), frame.raw)
    cv2.imwrite(str(CAPTURES / "smoke_base.png"), frame.base)
    print(f"capture ok via {backend}: raw={frame.raw.shape[1]}x{frame.raw.shape[0]} "
          f"base={frame.base.shape[1]}x{frame.base.shape[0]} -> {CAPTURES}/smoke_raw.png, smoke_base.png")
    return 0


def fit(win: GameWindow) -> int:
    if not win.find():
        print("game window not found")
        return 1
    plan = win.fit_to_16_9("width")
    print(f"fit plan: client={plan.client_w}x{plan.client_h} shrunk={plan.shrunk}")
    return smoke(win)


class _AlwaysForeground:
    """stoptest 只移動滑鼠，不需要前景；包一層略過前景核驗。"""

    def __init__(self, win: GameWindow) -> None:
        self._win = win

    def snapshot(self):
        return self._win.snapshot()

    def is_foreground(self):
        return True


def stoptest(win: GameWindow, simulate_f10: float | None, seconds: float = 10.0) -> int:
    if not win.find():
        print("game window not found")
        return 1
    snap = win.snapshot()
    g = snap.geometry
    backend = InputDispatcher(SendInputBackend())
    cancel = CancellationToken()
    takeovers: list[object] = []
    hot = HotkeyService(
        on_stop=make_stop_handler(cancel, backend),
        on_takeover=takeovers.append,
    )
    try:
        hot.start()
    except OSError as e:
        print(f"hotkey service failed to start: {e}")
        backend.close()
        return 1
    executor = ActionExecutor(backend, _AlwaysForeground(win))
    version = win.snapshot().version
    trigger = {"t": None}
    if simulate_f10 is not None:
        def fire():
            time.sleep(simulate_f10)
            trigger["t"] = time.perf_counter()
            tid = hot.hotkey_thread_id
            ctypes.windll.user32.PostThreadMessageW(tid, WM_HOTKEY, HOTKEY_ID, 0)
        import threading
        threading.Thread(target=fire, daemon=True).start()
    print(f"drawing circle for {seconds}s inside client area; press F10 to stop"
          + (f" (simulated F10 at {simulate_f10}s)" if simulate_f10 is not None else ""))
    cx, cy, r = 960, 540, 300
    start = time.perf_counter()
    stopped_at = None
    try:
        while time.perf_counter() - start < seconds:
            ang = (time.perf_counter() - start) / seconds * 2 * math.pi * 2
            intent = ActionIntent(
                ActionKind.MOVE, 0, version,
                point=(cx + r * math.cos(ang), cy + r * math.sin(ang)),
            )
            try:
                executor.execute(intent, cancel)
            except ActionRejected as e:
                if e.reason == "stopped":
                    stopped_at = time.perf_counter()
                    break
                raise
            if cancel.wait(0.008):
                stopped_at = time.perf_counter()
                break
    finally:
        hot.stop()
        backend.close()
    if stopped_at is None:
        print("completed 10s without F10")
        return 0
    t0 = hot.last_f10_keydown or trigger["t"]
    latency_ms = (stopped_at - t0) * 1000 if t0 else float("nan")
    src = "LL keyboard hook keydown" if hot.last_f10_keydown else "simulated WM_HOTKEY post"
    print(f"stopped: reason={cancel.reason} latency={latency_ms:.1f}ms (from {src}); "
          f"held_keys={sorted(backend.held)} takeover_events={len(takeovers)}")
    return 0 if latency_ms < 200 else 2


def run(win: GameWindow, args) -> int:
    from limbus_auto.dev_run import run_mirror

    return run_mirror(win, until=args.until, dry_run=args.dry_run, max_acts=args.max_acts, runs=args.runs)


def main() -> int:
    try:
        set_dpi_aware()
    except DpiError as e:
        print(f"DPI error: {e}")
        return 1
    p = argparse.ArgumentParser(prog="limbus_auto.dev")
    p.add_argument("cmd", choices=["smoke", "fit", "stoptest", "detect", "watch", "run"])
    p.add_argument("source", nargs="?", default=None, help="detect: PNG 路徑")
    p.add_argument("--live", action="store_true", help="detect: 截目前遊戲畫面")
    p.add_argument("--interval", type=float, default=2.0, help="watch: 截圖間隔秒")
    p.add_argument("--minutes", type=float, default=1.0, help="watch: 持續分鐘數")
    p.add_argument("--simulate-f10", type=float, default=None,
                   help="stoptest: N 秒後由程式對熱鍵執行緒投遞 WM_HOTKEY（不送任何按鍵）")
    p.add_argument("--until", default="first_battle", choices=["first_battle", "floor_end", "run_end"], help="run: 跑到哪裡結束")
    p.add_argument("--dry-run", action="store_true", help="run: 用 FakeInput，只印出將送的 intent，不送進遊戲")
    p.add_argument("--max-acts", type=int, default=None, help="run: 送出 N 個動作後結束（dry-run 預設 1）")
    p.add_argument("--runs", type=int, default=None, help="run: 連跑 N 輪（僅 --until run_end；預設用 profile 的 runs）")
    args = p.parse_args()
    win = GameWindow()
    if args.cmd == "detect":
        from limbus_auto.perception.devtools import run_detect

        return run_detect(args.source, args.live, win)
    if args.cmd == "watch":
        from limbus_auto.perception.devtools import run_watch

        return run_watch(win, args.interval, args.minutes)
    if args.cmd == "run":
        return run(win, args)
    if args.cmd == "smoke":
        return smoke(win)
    if args.cmd == "fit":
        return fit(win)
    return stoptest(win, args.simulate_f10)


if __name__ == "__main__":
    raise SystemExit(main())
