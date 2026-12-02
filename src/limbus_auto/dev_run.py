"""dev run：組裝 Controller 並跑鏡牢工作流（由 limbus_auto.dev 呼叫）。

--dry-run：實機截圖、FakeInput 只記錄不送；送出 max_acts（預設 1）個 intent 後結束，用來在不操作
遊戲的情況下驗證決策。沒有 --dry-run 才會真的送輸入（需使用者說「現在可以測」）。"""
from __future__ import annotations

import time
from pathlib import Path

from limbus_auto.config import schema
from limbus_auto.diagnostics.replay import FakeInput
from limbus_auto.diagnostics.trace import Trace
from limbus_auto.notify import ToastNotifier
from limbus_auto.perception.factory import PROJECT_ROOT, build_recognizer
from limbus_auto.perception.sensor import SceneSensor
from limbus_auto.platform.windows.capture import MssCapture, PrintWindowCapture
from limbus_auto.runtime.cancellation import CancellationToken
from limbus_auto.runtime.controller import Controller, ControllerConfig
from limbus_auto.runtime.executor import ActionExecutor
from limbus_auto.runtime.pause import PauseController
from limbus_auto.runtime.stop_handler import make_stop_handler
from limbus_auto.workflows.mirror import MirrorWorkflow

PROFILE = PROJECT_ROOT / "profiles" / "default.toml"


class _AlwaysForeground:
    """dry-run 不送真輸入，不要求遊戲在前景（執行這個指令時前景是終端機）。"""

    def __init__(self, win) -> None:
        self._win = win

    def snapshot(self):
        return self._win.snapshot()

    def is_foreground(self) -> bool:
        return True


class _FallbackCapture:
    def __init__(self, win) -> None:
        self._primary = PrintWindowCapture(win)
        self._fallback = MssCapture(win)

    def capture(self):
        res = self._primary.capture()
        return res if res.ok else self._fallback.capture()


def _save_pending(result, trace) -> None:
    """全讀不到的事件：把最後一幀存到 captures/pending/，供日後補 catalog／規則。"""
    if not result.detail.startswith("unknown_event"):
        return
    frames = sorted((result.dump_dir / "frames").glob("*.png")) if result.dump_dir else []
    if not frames:
        return
    out = Path("captures") / "pending"
    out.mkdir(parents=True, exist_ok=True)
    dst = out / f"{time.strftime('%Y%m%d_%H%M%S')}_unknown_event.png"
    dst.write_bytes(frames[-1].read_bytes())
    print(f"pending screenshot: {dst}")


def run_mirror(win, until: str, dry_run: bool, max_acts: int | None) -> int:
    if not win.find():
        print("game window not found")
        return 1
    support = win.check_supported()
    if not support.ok:
        print(f"unsupported window: {list(support.issues)}")
        return 1
    settings = schema.load(PROFILE)
    cancel = CancellationToken()
    trace = Trace(time.strftime("run_%Y%m%d_%H%M%S"), Path("traces"))
    sensor = SceneSensor(build_recognizer(settings.language, with_ocr=False))
    hot = backend = None
    if dry_run:
        input_port = FakeInput()
        window = _AlwaysForeground(win)
        max_acts = 1 if max_acts is None else max_acts
        notifier = None
    else:
        from limbus_auto.platform.windows.hotkeys import HotkeyService
        from limbus_auto.platform.windows.input import SendInputBackend
        from limbus_auto.runtime.dispatcher import InputDispatcher

        if not win.bring_to_foreground():
            print("could not bring the game to the foreground")
            return 1
        time.sleep(0.5)
        backend = input_port = InputDispatcher(SendInputBackend())
        window = win
        notifier = ToastNotifier(settings.notify_toast, settings.notify_sound)
    pause = PauseController(input_port)
    controller = Controller(
        capture=_FallbackCapture(win), sensor=sensor,
        executor=ActionExecutor(input_port, window), input_port=input_port,
        cancel=cancel, trace=trace, pause=pause, notifier=notifier,
        config=ControllerConfig(max_acts=max_acts, act_delay=tuple(settings.act_delay)),
    )
    if not dry_run:
        hot = HotkeyService(on_stop=make_stop_handler(cancel, input_port), on_takeover=pause.takeover)
        try:
            hot.start()
        except OSError as e:
            print(f"hotkey service failed to start: {e}")
            backend.close()
            return 1
        print("F10 = emergency stop; moving the mouse/keyboard pauses (resume is external)")
    try:
        workflow = MirrorWorkflow(settings, until)
        result = controller.run(workflow)
    finally:
        if hot:
            hot.stop()
        if backend:
            backend.close()
    for it in controller.intents:
        target = f"click base={tuple(round(v, 1) for v in it.point)}" if it.point else f"key {it.key}"
        print(f"[{'dry-run ' if dry_run else ''}intent] {target}  precondition={it.precondition} "
              f"expect={it.postcondition}")
    for e in trace.events:
        if e["kind"] in ("observe", "decision"):
            print(f"  {e['kind']}: " + ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("t", "kind")))
    for w in (workflow.shop, workflow.event, workflow.gift_get, workflow.reward_card, workflow.settlement):
        for note in w.notes:
            print(f"note: {note}")
    print(f"event catalog hits={workflow.event.catalog_hits} misses={workflow.event.catalog_misses}")
    _save_pending(result, trace)
    print(f"result: {result.reason.value} detail={result.detail} acts={result.acts} steps={result.steps} "
          f"dump={result.dump_dir}")
    return 0
