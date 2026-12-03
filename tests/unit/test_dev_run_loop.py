from limbus_auto.dev_run import resolve_runs, run_loop
from limbus_auto.domain.states import TerminationReason
from limbus_auto.runtime.controller import RunResult

OK = RunResult(TerminationReason.COMPLETED, "run_end_done")


def _seq(results):
    calls = []

    def run_once(i):
        calls.append(i)
        return results[i - 1]

    return run_once, calls


def test_all_runs_complete():
    run_once, calls = _seq([OK] * 3)
    completed, last = run_loop(3, run_once)
    assert (completed, last, calls) == (3, OK, [1, 2, 3])


def test_stops_after_non_run_end_done():
    bad = RunResult(TerminationReason.DEFEAT, "defeat")
    run_once, calls = _seq([OK, bad, OK])
    completed, last = run_loop(3, run_once)
    assert (completed, last, calls) == (1, bad, [1, 2])


def test_completed_with_other_detail_stops():
    other = RunResult(TerminationReason.COMPLETED, "first_battle_done")
    run_once, calls = _seq([other, OK])
    completed, last = run_loop(2, run_once)
    assert (completed, last, calls) == (0, other, [1])


def test_stops_when_cancelled():
    state = {"cancel": False}

    def run_once(i):
        state["cancel"] = i == 2
        return OK

    completed, _ = run_loop(5, run_once, lambda: state["cancel"])
    assert completed == 2


def test_resolve_runs():
    assert resolve_runs("run_end", None, 4) == 4  # --runs 未給 → settings.runs
    assert resolve_runs("run_end", 2, 4) == 2
    assert resolve_runs("floor_end", 9, 4) == 1  # 非 run_end 只跑一次
    assert resolve_runs("first_battle", None, 4) == 1


def test_run_mirror_gives_each_run_a_fresh_token_and_input(monkeypatch):
    # Codex 審查：控制器正常完成也會鎖存 cancel 並 halt 輸入；共用 token 時第二輪永遠跑不起來
    from types import SimpleNamespace

    import limbus_auto.dev_run as dr
    from limbus_auto.config.schema import Settings

    seen = []

    class FakeController:
        def __init__(self, cancel, input_port, **_kw):
            self.cancel, self.input = cancel, input_port

        def run(self, _workflow):
            seen.append((self.cancel.cancelled, id(self.cancel), id(self.input)))
            self.cancel.cancel("completed")  # 與 Controller._finish 相同
            return OK

    monkeypatch.setattr(dr, "Controller", FakeController)
    monkeypatch.setattr(dr, "MirrorWorkflow", lambda *a: None)
    monkeypatch.setattr(dr, "SceneSensor", lambda *a: None)
    monkeypatch.setattr(dr, "build_recognizer", lambda *a, **k: None)
    monkeypatch.setattr(dr, "_FallbackCapture", lambda win: None)
    monkeypatch.setattr(dr, "_print_summary", lambda *a: None)
    monkeypatch.setattr(dr.schema, "load", lambda _p: Settings())
    win = SimpleNamespace(find=lambda: True, check_supported=lambda: SimpleNamespace(ok=True, issues=()))
    assert dr.run_mirror(win, "run_end", dry_run=True, max_acts=None, runs=3) == 0
    assert [s[0] for s in seen] == [False, False, False]
    assert len({s[1] for s in seen}) == 3 and len({s[2] for s in seen}) == 3


def test_mirror_session_start_stop_resume_status(monkeypatch):
    # GUI 用：start() 背景執行、stop() 等同 F10（鎖存 session_stop＋取消目前這輪）、resume() 轉給目前的 PauseController
    import threading
    from types import SimpleNamespace

    import limbus_auto.dev_run as dr
    from limbus_auto.config.schema import Settings

    entered, release = threading.Event(), threading.Event()
    seen = {}

    class FakeController:
        def __init__(self, cancel, pause, input_port, **_kw):
            self.cancel, self.pause = cancel, pause

        def run(self, _workflow):
            seen["pause"] = self.pause
            self.pause.takeover()  # 模擬使用者接管 → 暫停
            entered.set()
            release.wait(5)
            self.cancel.cancel("user_stopped")
            return RunResult(TerminationReason.USER_STOPPED, "user_stopped")

    monkeypatch.setattr(dr, "Controller", FakeController)
    monkeypatch.setattr(dr, "MirrorWorkflow", lambda *a: None)
    monkeypatch.setattr(dr, "SceneSensor", lambda *a: None)
    monkeypatch.setattr(dr, "build_recognizer", lambda *a, **k: None)
    monkeypatch.setattr(dr, "_FallbackCapture", lambda win: None)
    monkeypatch.setattr(dr, "_print_summary", lambda *a: None)
    monkeypatch.setattr(dr.schema, "load", lambda _p: Settings())
    win = SimpleNamespace(find=lambda: True, check_supported=lambda: SimpleNamespace(ok=True, issues=()))
    lines = []
    s = dr.MirrorSession(win, "run_end", True, None, 3, log=lines.append)
    assert not s.running and s.status()["run_index"] == 0
    assert s.start() is True and s.start() is False
    assert entered.wait(5)
    st = s.status()
    assert st["running"] and st["paused"] and st["run_index"] == 1 and st["run_total"] == 3
    assert st["pause_reason"].startswith("user_takeover")
    s.resume()
    assert not s.paused and seen["pause"].generation == 1
    s.stop()
    release.set()
    s.join(5)
    st = s.status()
    assert not st["running"] and st["exit_code"] == 0 and st["last_result"] == "user_stopped user_stopped"
    assert st["run_index"] == 1  # session_stop 已鎖存，不會開第 2 輪
    assert any("runs: completed=0/3" in ln for ln in lines)


def test_live_resume_brings_the_game_back_to_the_foreground():
    # GUI 按「繼續」時前景是 GUI：要先切回遊戲再解除暫停
    from types import SimpleNamespace

    import limbus_auto.dev_run as dr
    from limbus_auto.diagnostics.replay import FakeInput
    from limbus_auto.runtime.pause import PauseController

    calls = []
    win = SimpleNamespace(bring_to_foreground=lambda: calls.append("fg") or True)
    s = dr.MirrorSession(win, "run_end", False, None, 1, log=lambda _l: None)
    pause = PauseController(FakeInput())
    pause.takeover()
    s._cur["pause"] = pause
    s.resume()
    assert calls == ["fg"] and not pause.paused
