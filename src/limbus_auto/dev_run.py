"""dev run：組裝 Controller 並跑鏡牢工作流（由 limbus_auto.dev 呼叫）。

--dry-run：實機截圖、FakeInput 只記錄不送；送出 max_acts（預設 1）個 intent 後結束，用來在不操作
遊戲的情況下驗證決策。沒有 --dry-run 才會真的送輸入（需使用者說「現在可以測」）。"""
from __future__ import annotations

import faulthandler
import sys
import threading
import time
from pathlib import Path

from limbus_auto.config import schema
from limbus_auto.domain.states import TerminationReason
from limbus_auto.diagnostics.replay import FakeInput
from limbus_auto.diagnostics.runlog import RunLog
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


def _level(text: str) -> str:
    low = str(text).lower()
    if any(w in low for w in ("crash", "failed", "error", "unsupported", "not found", "could not")):
        return "ERROR"
    if low.startswith(("note:", "pending", "warn")) or "unknown" in low or "postcondition_failed" in low:
        return "WARN"
    return "INFO"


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
        self._base_log = log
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
        self._runlog: RunLog | None = None
        self._log = self._log_with_file

    def _log_with_file(self, text: str) -> None:
        line = str(text)
        try:
            self._base_log(line)
        except Exception:
            pass
        rl = self._runlog
        if rl is not None:
            rl.write(_level(line), line, run_index=self._run_index, run_total=self._run_total)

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
            self._cur = {}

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
            self._cur = {}

    def _install_debug_hooks(self, runlog: RunLog, run_dir: Path) -> tuple:
        old_thread = threading.excepthook
        old_sys = sys.excepthook
        fh_fp = None
        try:
            fh_path = run_dir / "faulthandler.log"
            fh_path.parent.mkdir(parents=True, exist_ok=True)
            fh_fp = open(fh_path, "a", encoding="utf-8")
            faulthandler.enable(file=fh_fp, all_threads=True)
        except Exception:
            fh_fp = None

        def on_thread(args):
            runlog.error("unhandled thread exception", thread=getattr(args.thread, "name", "?"),
                         exc=repr(args.exc_value))
            try:
                old_thread(args)
            except Exception:
                pass

        def on_sys(exc_type, exc, tb):
            runlog.error("unhandled exception", exc=repr(exc))
            try:
                old_sys(exc_type, exc, tb)
            except Exception:
                pass

        threading.excepthook = on_thread
        sys.excepthook = on_sys
        return old_thread, old_sys, fh_fp

    @staticmethod
    def _restore_debug_hooks(state: tuple) -> None:
        old_thread, old_sys, fh_fp = state
        threading.excepthook = old_thread
        sys.excepthook = old_sys
        try:
            faulthandler.disable()
        except Exception:
            pass
        try:
            if fh_fp is not None:
                fh_fp.flush()
                fh_fp.close()
        except Exception:
            pass

    # ---------------- 實際流程 ----------------
    def _run_inner(self) -> int:
        win, until, dry_run, log = self.win, self.until, self.dry_run, self._log
        max_acts = self.max_acts
        stamp = time.strftime("run_%Y%m%d_%H%M%S")
        run_dir = Path("traces") / stamp
        run_dir.mkdir(parents=True, exist_ok=True)
        runlog = RunLog(run_dir / "run.log").open()
        self._runlog = runlog
        hooks = self._install_debug_hooks(runlog, run_dir)
        runlog.info("session start", until=until, dry_run=dry_run, max_acts=max_acts, runs=self.runs, run_dir=str(run_dir))
        try:
            if not win.find():
                log("game window not found")
                runlog.error("game window not found")
                return 1
            support = win.check_supported()
            if not support.ok:
                log(f"unsupported window: {list(support.issues)}")
                runlog.error("unsupported window", issues=list(support.issues))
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
                    runlog.error("bring_to_foreground failed at start")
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
                runlog.info("round context ready", cancelled=session_stop.cancelled)

            new_round()
            if not dry_run:
                hot = HotkeyService(
                    on_stop=self.stop,
                    on_takeover=lambda e=None: (runlog.info("takeover", source=getattr(e, "source", "?")), cur["pause"].takeover(e))[1],
                    takeover_enabled=lambda: self._running,
                )
                try:
                    hot.start()
                    runlog.info("hotkey started")
                except OSError as e:
                    log(f"hotkey service failed to start: {e}")
                    runlog.error("hotkey start failed", error=str(e))
                    cur["input"].close()
                    return 1
                log("F10 = emergency stop; moving the mouse/keyboard pauses (auto-resume after idle)")
            n = resolve_runs(until, self.runs, settings.runs)
            self._run_total = n
            runlog.info("run plan", total_runs=n)

            def run_once(i: int):
                if i > 1:
                    new_round()
                self._run_index = i
                trace = Trace(
                    stamp if n == 1 else f"{stamp}_r{i}",
                    Path("traces"),
                    on_event=lambda ev, idx=i: runlog.info(
                        f"trace.{ev.get('kind', 'event')}", run_index=idx,
                        **{k: v for k, v in ev.items() if k not in ("t", "kind", "hits")}),
                )
                self._trace = trace
                runlog.info("run begin", run_index=i, trace_dir=str(trace.dir))
                controller = Controller(
                    capture=capture, sensor=sensor, executor=ActionExecutor(cur["input"], window, paused=lambda: cur["pause"].paused),
                    input_port=cur["input"], cancel=cur["cancel"], trace=trace, pause=cur["pause"],
                    notifier=notifier,
                    bring_to_foreground=(lambda: True) if dry_run else (lambda: win.bring_to_foreground(attempts=1)),
                    event_log=lambda msg, fields, idx=i: runlog.info(msg, run_index=idx, **fields),
                    config=ControllerConfig(
                        max_acts=max_acts,
                        act_delay=tuple(settings.act_delay),
                        takeover_resume_sec=settings.takeover_resume_sec,
                    ),
                )
                workflow = MirrorWorkflow(settings, until)
                result = controller.run(workflow)
                self._last_result = f"{result.reason.value} {result.detail}"
                runlog.info("run end", run_index=i, reason=result.reason.value, detail=result.detail,
                            acts=result.acts, steps=result.steps, dump=str(result.dump_dir) if result.dump_dir else "")
                _print_summary(controller, trace, workflow, result, dry_run, log)
                if not dry_run:
                    record_pack_stats(workflow, result)
                return result

            completed, last = 0, None
            try:
                completed, last = run_loop(n, run_once, lambda: session_stop.cancelled, log)
            finally:
                self._running = False
                runlog.info("session stopping", completed=completed)
                if hot:
                    try:
                        hot.stop()
                    except Exception:
                        runlog.exception("hotkey stop failed")
                inp = cur.get("input")
                if inp is not None and hasattr(inp, "close"):
                    try:
                        inp.close()
                    except Exception:
                        runlog.exception("input close failed")
                self._cur = {}
            if n > 1 and last is not None:
                log(f"runs: completed={completed}/{n} last={last.reason.value} {last.detail}")
            runlog.info("session done", completed=completed, total=n,
                        last_reason=last.reason.value if last else "", last_detail=last.detail if last else "")
            return 0
        except Exception:
            runlog.exception("session crashed")
            raise
        finally:
            try:
                runlog.info("session cleanup")
            except Exception:
                pass
            self._restore_debug_hooks(hooks)
            runlog.close()
            self._runlog = None


def run_mirror(win, until: str, dry_run: bool, max_acts: int | None, runs: int | None = None) -> int:
    return MirrorSession(win, until, dry_run, max_acts, runs).run()
