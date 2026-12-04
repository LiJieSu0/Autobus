"""dev run：組裝 Controller 並跑鏡牢工作流（由 limbus_auto.dev 呼叫）。

--dry-run：實機截圖、FakeInput 只記錄不送；送出 max_acts（預設 1）個 intent 後結束，用來在不操作
遊戲的情況下驗證決策。沒有 --dry-run 才會真的送輸入（需使用者說「現在可以測」）。"""
from __future__ import annotations

import threading
import time
from pathlib import Path

from limbus_auto.config import schema
from limbus_auto.domain.states import TerminationReason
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


def _save_pending(result, trace, log=print) -> None:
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
    log(f"pending screenshot: {dst}")


PACK_STATS = Path("traces") / "pack_stats.jsonl"


def record_pack_stats(workflow, result, path: Path = PACK_STATS) -> None:
    """每輪一行：選過的主題包（依序）與結果，之後拿來調整黑白名單（使用者 2026-12-04：先只記錄）。"""
    import json

    row = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "result": result.reason.value, "detail": result.detail,
           "packs": list(getattr(workflow.theme_pack, "picks", [])),
           "defeat": result.detail in ("run_end_defeat",) or result.reason is TerminationReason.DEFEAT}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def resolve_runs(until: str, runs: int | None, default: int) -> int:
    """連跑輪數：只有 until=run_end 才連跑；--runs 未給時用 settings.runs。"""
    if until != "run_end":
        return 1
    return max(1, default if runs is None else runs)


def run_loop(n: int, run_once, cancelled=lambda: False, log=print):
    """最多跑 n 輪；僅 completed/run_end_done（或戰敗後自動結算的 run_end_defeat）且未取消才續跑。
    回傳 (完成輪數, 最後一輪結果)。"""
    completed, last = 0, None
    for i in range(1, n + 1):
        if n > 1:
            log(f"=== run {i}/{n} ===")
        last = run_once(i)
        if last.reason is not TerminationReason.COMPLETED or last.detail not in ("run_end_done", "run_end_defeat"):
            break
        if last.detail == "run_end_defeat":
            log(f"run {i}: ended in defeat (auto-settled)")
        completed += 1
        if cancelled():
            break
    return completed, last


def _print_summary(controller, trace, workflow, result, dry_run: bool, log=print) -> None:
    for it in controller.intents:
        target = f"click base={tuple(round(v, 1) for v in it.point)}" if it.point else f"key {it.key}"
        log(f"[{'dry-run ' if dry_run else ''}intent] {target}  precondition={it.precondition} "
              f"expect={it.postcondition}")
    for e in trace.events:
        if e["kind"] in ("observe", "decision"):
            log(f"  {e['kind']}: " + ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("t", "kind")))
    for w in (workflow.shop, workflow.event, workflow.gift_get, workflow.reward_card, workflow.settlement,
              workflow.defeat):
        for note in w.notes:
            log(f"note: {note}")
    log(f"event catalog hits={workflow.event.catalog_hits} misses={workflow.event.catalog_misses}")
    _save_pending(result, trace, log)
    log(f"result: {result.reason.value} detail={result.detail} acts={result.acts} steps={result.steps} "
          f"dump={result.dump_dir}")


class MirrorSession:
    """一次（可連跑多輪）鏡牢工作階段。CLI 用 run()（阻塞）；GUI 用 start()（背景執行緒）＋
    stop()／resume()／status()。log 預設 print，GUI 傳入自己的收集函式。"""

    def __init__(self, win, until: str, dry_run: bool, max_acts: int | None, runs: int | None = None,
                 log=print) -> None:
        self.win, self.until, self.dry_run, self.max_acts, self.runs = win, until, dry_run, max_acts, runs
        self._log = log
        self._lock = threading.Lock()
        self._session_stop = CancellationToken()
        self._cur: dict = {}
        self._thread: threading.Thread | None = None
        self._running = False
        self._run_index = 0
        self._run_total = 0
        self._last_result: str | None = None
        self._exit_code: int | None = None
        self._trace = None

    # ---------------- 狀態／控制（可跨執行緒呼叫） ----------------
    @property
    def running(self) -> bool:
        return self._running

    @property
    def paused(self) -> bool:
        pause = self._cur.get("pause")
        return bool(self._running and pause is not None and pause.paused)

    @property
    def pause_reason(self) -> str:
        pause = self._cur.get("pause")
        return pause.reason if pause is not None else ""

    @property
    def exit_code(self) -> int | None:
        return self._exit_code

    @property
    def trace(self):
        """目前（或最後一輪）的 Trace；GUI 由此取決策事件與關鍵幀目錄。"""
        return self._trace

    def status(self) -> dict:
        return {
            "running": self._running, "paused": self.paused, "pause_reason": self.pause_reason,
            "run_index": self._run_index, "run_total": self._run_total,
            "last_result": self._last_result, "exit_code": self._exit_code, "dry_run": self.dry_run,
        }

    def stop(self) -> None:
        """與 F10 相同：鎖存整個連跑的 stop，並停掉目前這一輪（cancel＋halt 輸入）。"""
        self._session_stop.cancel("user_stopped")
        cur = self._cur
        if cur.get("cancel") is not None:
            make_stop_handler(cur["cancel"], cur["input"])()

    def resume(self) -> None:
        """使用者接管暫停後的「繼續」（控制器會重新觀察、重置工作流，不從中斷步驟續做）。"""
        pause = self._cur.get("pause")
        if pause is not None:
            if not self.dry_run:  # GUI 按「繼續」時前景是 GUI：先把遊戲切回前景，否則每個動作都被 not_foreground 拒絕
                if not self.win.bring_to_foreground():
                    self._log("resume: could not bring the game to the foreground")
            pause.resume()

    def start(self) -> bool:
        """背景執行緒啟動；已在跑回傳 False。"""
        with self._lock:
            if self._running:
                return False
            self._running = True
            self._exit_code = None
        self._thread = threading.Thread(target=self._thread_main, name="mirror-session", daemon=True)
        self._thread.start()
        return True

    def join(self, timeout: float | None = None) -> None:
        if self._thread is not None:
            self._thread.join(timeout)

    def _thread_main(self) -> None:
        try:
            self._exit_code = self._run_inner()
        except Exception as e:  # noqa: BLE001  背景執行緒不能讓例外悄悄消失
            self._log(f"session crashed: {type(e).__name__}: {e}")
            self._exit_code = 1
        finally:
            self._running = False

    def run(self) -> int:
        """阻塞執行（CLI）。"""
        with self._lock:
            self._running = True
            self._exit_code = None
        try:
            self._exit_code = self._run_inner()
            return self._exit_code
        finally:
            self._running = False

    # ---------------- 實際流程 ----------------
    def _run_inner(self) -> int:
        win, until, dry_run, log = self.win, self.until, self.dry_run, self._log
        max_acts = self.max_acts
        if not win.find():
            log("game window not found")
            return 1
        support = win.check_supported()
        if not support.ok:
            log(f"unsupported window: {list(support.issues)}")
            return 1
        settings = schema.load(PROFILE)
        sensor = SceneSensor(build_recognizer(settings.language, with_ocr=False))
        hot = None
        if dry_run:
            window = _AlwaysForeground(win)
            max_acts = 1 if max_acts is None else max_acts
            notifier = None
            new_input = FakeInput
        else:
            from limbus_auto.platform.windows.hotkeys import HotkeyService
            from limbus_auto.platform.windows.input import SendInputBackend
            from limbus_auto.runtime.dispatcher import InputDispatcher

            if not win.bring_to_foreground():
                log("could not bring the game to the foreground")
                return 1
            time.sleep(0.5)
            window = win
            notifier = ToastNotifier(settings.notify_toast, settings.notify_sound)
            new_input = lambda: InputDispatcher(SendInputBackend())  # noqa: E731
        capture = _FallbackCapture(win)
        # 控制器結束（含正常完成）會鎖存 cancel 並 halt 輸入，所以每輪換新的 token／輸入／暫停；
        # F10／stop() 另外鎖存整個連跑的 session_stop，轉給目前這一輪
        session_stop = self._session_stop
        cur = self._cur

        def new_round() -> None:
            old = cur.get("input")
            if old is not None and hasattr(old, "close"):
                old.close()
            cur["cancel"] = CancellationToken()
            cur["input"] = new_input()
            cur["pause"] = PauseController(cur["input"])
            if session_stop.cancelled:  # stop() 恰在換輪時按下：新一輪一出生就是取消狀態
                cur["cancel"].cancel("user_stopped")

        new_round()
        if not dry_run:
            hot = HotkeyService(on_stop=self.stop, on_takeover=lambda e=None: cur["pause"].takeover(e))
            try:
                hot.start()
            except OSError as e:
                log(f"hotkey service failed to start: {e}")
                cur["input"].close()
                return 1
            log("F10 = emergency stop; moving the mouse/keyboard pauses (resume is external)")
        n = resolve_runs(until, self.runs, settings.runs)
        self._run_total = n
        stamp = time.strftime("run_%Y%m%d_%H%M%S")

        def run_once(i: int):
            if i > 1:
                new_round()
            self._run_index = i
            trace = Trace(stamp if n == 1 else f"{stamp}_r{i}", Path("traces"))
            self._trace = trace
            controller = Controller(
                capture=capture, sensor=sensor, executor=ActionExecutor(cur["input"], window, paused=lambda: cur["pause"].paused),
                input_port=cur["input"], cancel=cur["cancel"], trace=trace, pause=cur["pause"],
                notifier=notifier,
                config=ControllerConfig(max_acts=max_acts, act_delay=tuple(settings.act_delay)),
            )
            workflow = MirrorWorkflow(settings, until)
            result = controller.run(workflow)
            self._last_result = f"{result.reason.value} {result.detail}"
            _print_summary(controller, trace, workflow, result, dry_run, log)
            if not dry_run:
                record_pack_stats(workflow, result)
            return result

        try:
            completed, last = run_loop(n, run_once, lambda: session_stop.cancelled, log)
        finally:
            if hot:
                hot.stop()
            if hasattr(cur["input"], "close"):
                cur["input"].close()
        if n > 1:
            log(f"runs: completed={completed}/{n} last={last.reason.value} {last.detail}")
        return 0


def run_mirror(win, until: str, dry_run: bool, max_acts: int | None, runs: int | None = None) -> int:
    return MirrorSession(win, until, dry_run, max_acts, runs).run()
