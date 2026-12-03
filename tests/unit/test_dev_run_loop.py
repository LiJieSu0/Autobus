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
