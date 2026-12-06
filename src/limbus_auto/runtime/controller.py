"""觀察 → 決策 → 動作 → 驗證 迴圈。

每步：截圖（一致性截圖）→ Observation → 工作流 step() → Act／Wait／Stop／Finished。
Act 經唯一 executor 送出後，以新幀驗證後置條件；驗證用的幀會直接當作下一步的觀察
（每個畫面只被觀察一次）。戰敗場景在任何地方出現都立即停止，不送任何輸入。
若工作流宣告 handles_defeat（普通鏡牢 run_end，使用者 2026-12-04 決定），戰敗不停止，
改交給工作流走「Accept results → 結算」；其餘工作流維持立即停止。
所有等待都走 sleeper（可取消、測試可注入虛擬時鐘）。"""
from __future__ import annotations

import json
import random
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

from limbus_auto.diagnostics.trace import Trace
from limbus_auto.domain.actions import ActionIntent, ActionKind
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Act, Expect, Finished, Stop, Wait
from limbus_auto.imaging.context import FrameContext
from limbus_auto.imaging.frame import ClientGeometry, Frame, WindowSnapshot
from limbus_auto.notify import Notifier, notify_async
from limbus_auto.perception.view import Sensor, View
from limbus_auto.platform.windows.capture import CapturePort
from limbus_auto.runtime.cancellation import CancellationToken
from limbus_auto.runtime.executor import ActionExecutor, ActionRejected
from limbus_auto.runtime.pause import PauseController
from limbus_auto.runtime.ports import InputPort
from limbus_auto.runtime.progress import ProgressMonitor

Sleeper = Callable[[float, CancellationToken], bool]  # 回傳 True 表示已取消


def real_sleeper(seconds: float, cancel: CancellationToken) -> bool:
    return cancel.wait(seconds)


class Workflow(Protocol):
    def step(self, view: View): ...
    def on_resume(self) -> None: ...


@dataclass(frozen=True)
class ControllerConfig:
    poll_interval: float = 0.3
    act_ttl: float = 5.0
    recheck_after: float = 2.0  # 從截圖到決策完成超過這麼久，送出前重看一次
    capture_retries: int = 3
    max_rejects: int = 3
    max_retries: int = 2  # 同一個動作後置條件連續失敗的重試上限
    max_acts: int | None = None  # dry-run 用：送出 N 個動作後結束（不驗證）
    act_delay: tuple[float, float] = (0.0, 0.0)  # 每個動作送出後的隨機停頓 [min, max] 秒
    takeover_resume_sec: float = 0.0  # 真人接管後停止操作幾秒自動恢復；0 = 只手動繼續
    stuck_sec: float = 45.0  # 主迴圈超過這麼久沒心跳就自動留證據（0 = 停用）
    seed: int | None = None


@dataclass(frozen=True)
class RunResult:
    reason: TerminationReason
    detail: str = ""
    acts: int = 0
    steps: int = 0
    dump_dir: Path | None = None


def is_defeat(view: View) -> bool:
    obs = view.obs
    return (
        obs.scene == "defeat"
        or "defeat" in obs.evidence.get("hits", {})
        or any(c.id == "defeat" for c in obs.candidates)
    )


class Controller:
    def __init__(
        self,
        *,
        capture: CapturePort,
        sensor: Sensor,
        executor: ActionExecutor,
        input_port: InputPort,
        cancel: CancellationToken,
        trace: Trace,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Sleeper = real_sleeper,
        progress: ProgressMonitor | None = None,
        pause: PauseController | None = None,
        notifier: Notifier | None = None,
        bring_to_foreground: Callable[[], bool] = lambda: True,
        event_log: Callable[[str, dict[str, Any]], None] | None = None,
        config: ControllerConfig = ControllerConfig(),
    ) -> None:
        self._capture = capture
        self._sensor = sensor
        self._executor = executor
        self._input = input_port
        self._cancel = cancel
        self._trace = trace
        self._clock = clock
        self._sleep = sleeper
        self._progress = progress or ProgressMonitor(clock)
        self._pause = pause or PauseController(input_port, clock=clock)
        self._notifier = notifier
        self._bring_foreground = bring_to_foreground
        self._event_log = event_log
        self._cfg = config
        self._rng = random.Random(config.seed)
        self._frame_id = 0
        self._carry: View | None = None
        self._acts = 0
        self._steps = 0
        self._rejects = 0
        self._failures = 0
        self._pause_gen = self._pause.generation
        self._last_fg_attempt = 0.0
        self._last_key_scene: str | None = None
        self._handles_defeat = False
        self._defeat_noted = False
        self._last_frame = None
        self._last_heartbeat = self._clock()
        self._watchdog: threading.Thread | None = None
        self._watchdog_stop = threading.Event()
        self._stuck_dumped = False
        self.intents: list[ActionIntent] = []

    @property
    def pause(self) -> PauseController:
        return self._pause

    def _log(self, msg: str, **fields: Any) -> None:
        if self._event_log is None:
            return
        try:
            self._event_log(msg, fields)
        except Exception:
            pass

    def _heartbeat(self, where: str = "") -> None:
        self._last_heartbeat = self._clock()
        if where:
            self._log("heartbeat", where=where, scene=self._last_key_scene, acts=self._acts, steps=self._steps)

    # ---------------- 主迴圈 ----------------
    def run(self, workflow: Workflow) -> RunResult:
        self._handles_defeat = bool(getattr(workflow, "handles_defeat", False))
        self._start_watchdog()
        self._log("controller start", takeover_resume_sec=self._cfg.takeover_resume_sec, stuck_sec=self._cfg.stuck_sec)
        try:
            while True:
                self._heartbeat()
                if self._cancel.cancelled:
                    return self._finish(TerminationReason.USER_STOPPED, self._cancel.reason)
                if self._pause.paused:
                    self._input.release_all()
                    if self._maybe_auto_resume():
                        continue
                    self._sleep(self._cfg.poll_interval, self._cancel)
                    continue
                if self._pause.generation != self._pause_gen:
                    self._after_resume(workflow)
                view = self._carry
                self._carry = None
                if view is None:
                    view = self._observe()
                if isinstance(view, RunResult):
                    return view
                if view is None:  # 取消，回到迴圈頂端處理
                    continue
                if is_defeat(view) and not self._defeat_passthrough():
                    return self._finish(TerminationReason.DEFEAT, "defeat_scene")
                verdict = self._progress.observe(view.scene)
                if verdict:
                    self._save_stuck_evidence(f"progress_{verdict.reason.value}", verdict.detail)
                    return self._finish(verdict.reason, verdict.detail)
                self._steps += 1
                step = workflow.step(view)
                self._trace.event(
                    "decision", scene=view.scene, step=type(step).__name__,
                    reason=getattr(step, "reason", getattr(step, "detail", "")),
                )
                self._log("decision", scene=view.scene, step=type(step).__name__,
                          reason=getattr(step, "reason", getattr(step, "detail", "")))
                if isinstance(step, Stop):
                    return self._finish(step.reason, step.detail)
                if isinstance(step, Finished):
                    return self._finish(TerminationReason.COMPLETED, step.detail)
                if isinstance(step, Wait):
                    self._sleep(step.seconds, self._cancel)
                    continue
                if self._clock() - view.frame.timestamp > self._cfg.recheck_after:
                    # 決策太久（商店／事件 OCR 實測可達 11 秒）：送出前重看一次（Codex 審查 #1）
                    fresh = self._observe()
                    if isinstance(fresh, RunResult):
                        return fresh
                    if fresh is None:
                        continue
                    if is_defeat(fresh) and not self._defeat_passthrough():
                        return self._finish(TerminationReason.DEFEAT, "defeat_scene")
                    if fresh.scene != view.scene:  # 畫面已換：舊決策作廢，用新畫面重新決策
                        self._trace.event("stale_decision", scene=view.scene, now=fresh.scene,
                                          reason=getattr(step, "reason", ""))
                        self._log("stale_decision", scene=view.scene, now=fresh.scene)
                        self._carry = fresh
                        continue
                result = self._act(view, step)
                if result is not None:
                    return result
        finally:
            self._stop_watchdog()

    def _defeat_passthrough(self) -> bool:
        """工作流自己處理戰敗時回 True（每輪只記一次 trace 事件並通知）；否則呼叫端要立即停止。"""
        if not self._handles_defeat:
            return False
        if not self._defeat_noted:
            self._defeat_noted = True
            self._trace.event("defeat_detected")
            notify_async(self._notifier, "limbus-auto: defeat", "戰敗，自動結算中")
        return True

    # ---------------- 觀察 ----------------
    def _maybe_auto_resume(self) -> bool:
        idle_sec = self._cfg.takeover_resume_sec
        if idle_sec <= 0 or not self._pause.paused or self._cancel.cancelled:
            return False
        now = self._clock()
        if (now - self._pause.last_takeover_at) < idle_sec:
            return False
        if (now - self._last_fg_attempt) < 5.0:
            return False
        self._last_fg_attempt = now
        if not self._bring_foreground():
            self._trace.event("auto_resume_blocked", reason="foreground_failed")
            return False
        if self._pause.auto_resume(idle_sec, self._clock()):
            self._trace.event("auto_resume", idle_sec=idle_sec)
            return True
        return False

    def _start_watchdog(self) -> None:
        sec = self._cfg.stuck_sec
        if sec <= 0:
            return
        self._watchdog_stop.clear()
        self._watchdog = threading.Thread(target=self._watchdog_loop, name="controller-watchdog", daemon=True)
        self._watchdog.start()

    def _stop_watchdog(self) -> None:
        self._watchdog_stop.set()
        t = self._watchdog
        if t is not None:
            t.join(timeout=1.0)

    def _watchdog_loop(self) -> None:
        sec = self._cfg.stuck_sec
        while not self._watchdog_stop.wait(5.0):
            if self._cancel.cancelled:
                return
            idle = self._clock() - self._last_heartbeat
            if idle < sec:
                continue
            detail = f"idle_{idle:.1f}s"
            self._log("watchdog stuck", idle_sec=round(idle, 1), scene=self._last_key_scene, acts=self._acts, steps=self._steps)
            self._save_stuck_evidence("watchdog", detail, once=True)
            try:
                import faulthandler
                p = self._trace.dir / "stuck_traceback.txt"
                p.parent.mkdir(parents=True, exist_ok=True)
                with open(p, "a", encoding="utf-8") as f:
                    f.write(f"\n=== watchdog stuck {detail} scene={self._last_key_scene} acts={self._acts} steps={self._steps} ===\n")
                    faulthandler.dump_traceback(file=f, all_threads=True)
            except Exception:
                pass
            try:
                self._trace.dump(f"watchdog_stuck:{detail}")
            except Exception:
                pass
            return

    def _save_stuck_evidence(self, kind: str, detail: str = "", *, once: bool = False) -> None:
        if once and self._stuck_dumped:
            return
        if once:
            self._stuck_dumped = True
        frame = self._last_frame
        path = None
        if frame is not None:
            try:
                path = self._trace.save_image(f"stuck_{kind}", frame, subdir="stuck")
            except Exception:
                path = None
        self._log("stuck evidence", kind=kind, detail=detail, image=str(path) if path else "")

    def _after_resume(self, workflow: Workflow) -> None:
        self._pause_gen = self._pause.generation
        self._carry = None
        self._failures = 0
        self._progress.reset()
        workflow.on_resume()
        self._trace.event("resumed")
        self._log("resumed")

    def _observe(self) -> View | RunResult | None:
        err = ""
        for _ in range(max(1, self._cfg.capture_retries)):
            self._heartbeat("capture")
            res = self._capture.capture()
            if res.ok:
                return self._make_view(res)
            err = res.error
            self._log("capture failed", error=err)
            if self._sleep(0.2, self._cancel):
                return None
        self._save_stuck_evidence("capture_failed", err)
        return self._finish(TerminationReason.UNKNOWN, f"capture_failed:{err}")

    def _make_view(self, res) -> View:
        self._frame_id += 1
        img = res.image
        snap = res.snapshot
        if snap is None:
            h, w = img.shape[:2]
            snap = WindowSnapshot(0, 0, ClientGeometry(0, 0, w, h), 0)
        frame = Frame(self._frame_id, self._clock(), snap, img)
        ctx = FrameContext(frame)
        obs = self._sensor.observe(ctx)
        self._last_frame = frame.raw
        self._trace.add_frame(frame.frame_id, frame.raw)
        extra: dict = {}
        if obs.scene != self._last_key_scene:  # 場景切換：存一張關鍵幀
            self._last_key_scene = obs.scene
            kf = self._trace.keyframe(f"scene_{obs.scene}", frame.raw)
            if kf is not None:
                extra["keyframe"] = kf.name
        self._trace.event(
            "observe", frame=frame.frame_id, scene=obs.scene,
            ambiguous=obs.evidence.get("ambiguous", False),
            hits=_box_hits(obs.evidence.get("hits")), **extra,
        )
        self._heartbeat("observe")
        return View(frame, obs, ctx, self._sensor)

    # ---------------- 動作與驗證 ----------------
    def _act(self, view: View, act: Act) -> RunResult | None:
        if self._pause.paused:
            return None
        target = act.key if act.kind is ActionKind.KEY else (act.point, act.point2)
        verdict = self._progress.acted((view.scene, act.kind.value, target))
        if verdict:
            self._save_stuck_evidence(f"progress_{verdict.reason.value}", verdict.detail)
            return self._finish(verdict.reason, verdict.detail)
        frame = view.frame
        intent = ActionIntent(
            act.kind, frame.frame_id, frame.geometry_version,
            point=act.point, key=act.key, point2=act.point2, duration=act.duration,
            deadline=self._clock() + self._cfg.act_ttl,
            precondition=view.scene, postcondition=act.expect.description,
            retryable=act.retryable, generation=frame.generation,
        )
        try:
            self._executor.execute(intent, self._cancel)
        except ActionRejected as e:
            if e.reason == "stopped":
                return self._finish(TerminationReason.USER_STOPPED, self._cancel.reason or str(e))
            self._progress.unacted()  # 沒送出的動作不算「重複動作」（live 12/03：繼續後遊戲不在前景，拒絕 4 次被判卡住）
            if e.reason == "paused":  # 送出途中被接管：動作作廢，等「繼續」後重新觀察
                self._trace.event("act_rejected", reason="paused")
                self._log("act rejected", reason="paused")
                return None
            self._rejects += 1
            self._trace.event("act_rejected", reason=e.reason, n=self._rejects)
            self._log("act rejected", reason=e.reason, n=self._rejects)
            if self._rejects > self._cfg.max_rejects:
                self._save_stuck_evidence("action_rejected", e.reason)
                return self._finish(TerminationReason.UNKNOWN, f"action_rejected:{e.reason}")
            self._sleep(0.5, self._cancel)
            return None
        self._rejects = 0
        self._acts += 1
        self._trace.event("act", frame=frame.frame_id, act_kind=act.kind.value, point=act.point,
                          key=act.key, reason=act.reason, expect=act.expect.description)
        self._log("act", act_kind=act.kind.value, point=act.point, key=act.key, reason=act.reason)
        self._trace.keyframe(f"act_{act.reason}", frame.raw)  # 動作當下看到的畫面（決策依據）
        self.intents.append(intent)
        self._heartbeat("act")
        if self._cfg.max_acts is not None and self._acts >= self._cfg.max_acts:
            return self._finish(TerminationReason.COMPLETED, "max_acts_reached")
        lo, hi = self._cfg.act_delay
        if hi > 0 and self._sleep(self._rng.uniform(lo, hi), self._cancel):  # 使用者要求：動作間隔隨機、不要太快
            return self._finish(TerminationReason.USER_STOPPED, self._cancel.reason)
        status, last = self._verify(act.expect)
        if status == "ok":
            self._failures = 0
            self._carry = last
            return None
        if status == "defeat":
            return self._finish(TerminationReason.DEFEAT, "defeat_scene")
        if status == "cancelled":
            return self._finish(TerminationReason.USER_STOPPED, self._cancel.reason)
        if status == "paused":
            return None
        if status == "capture_failed":
            self._save_stuck_evidence("verify_capture_failed", str(last))
            return self._finish(TerminationReason.UNKNOWN, f"capture_failed:{last}")
        self._failures += 1
        self._carry = last
        self._trace.event("postcondition_failed", expect=act.expect.description, n=self._failures)
        self._log("postcondition failed", expect=act.expect.description, n=self._failures, retryable=act.retryable)
        if act.retryable and self._failures <= self._cfg.max_retries:
            return None
        self._save_stuck_evidence("postcondition_failed", act.expect.description or act.reason)
        return self._finish(
            TerminationReason.UNKNOWN, f"postcondition_failed:{act.expect.description or act.reason}"
        )

    def _verify(self, expect: Expect):
        """回傳 (status, view|error)。status: ok|timeout|defeat|cancelled|paused|capture_failed。"""
        deadline = self._clock() + expect.timeout
        last: View | None = None
        while True:
            if self._sleep(self._cfg.poll_interval, self._cancel):
                return "cancelled", last
            if self._pause.paused:
                return "paused", last
            res = self._capture.capture()
            if not res.ok:
                if self._clock() > deadline:
                    return "capture_failed", res.error
                continue
            view = self._make_view(res)
            last = view
            if is_defeat(view) and not self._defeat_passthrough():
                return "defeat", view
            # 工作流自己處理戰敗時照常驗證（實機 12/04：戰敗彈窗本身就是 defeat 場景，
            # 若一看到就算通過，Confirm 會被連點到 repeated_action）
            if self._satisfied(expect, view):
                return "ok", view
            if self._clock() > deadline:
                return "timeout", view

    @staticmethod
    def _satisfied(expect: Expect, view: View) -> bool:
        if expect.scenes and view.scene not in expect.scenes:
            return False
        return expect.check is None or bool(expect.check(view))

    # ---------------- 結束 ----------------
    def _finish(self, reason: TerminationReason, detail: str = "") -> RunResult:
        """先關輸入（鎖存閘門）→ trace dump → 非同步通知；後兩者失敗都不影響停止。"""
        self._log("finish", reason=reason.value, detail=detail, acts=self._acts, steps=self._steps)
        self._cancel.cancel(reason.value)
        self._input.halt()
        dump: Path | None = None
        self._trace.event("stop", reason=reason.value, detail=detail)
        try:
            dump = self._trace.dump(f"{reason.value}:{detail}")
        except OSError:
            dump = None
        notify_async(self._notifier, f"limbus-auto: {reason.value}", detail or reason.value)
        return RunResult(reason, detail, self._acts, self._steps, dump)


def _box_hits(hits) -> list[dict]:
    """observe 證據 → 精簡的 box 命中清單（略過 OCR 命中），供儀表板疊辨識框。"""
    out: list[dict] = []
    if not isinstance(hits, dict):
        return out
    for scene, lst in hits.items():
        for h in lst or []:
            box = h.get("box") if isinstance(h, dict) else None
            if not box or len(box) != 4:
                continue
            out.append({"scene": scene, "anchor": h.get("anchor"),
                        "box": [int(round(v)) for v in box],
                        "score": round(float(h.get("score", 0.0)), 3)})
    return out
