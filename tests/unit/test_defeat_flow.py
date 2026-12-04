"""戰敗自動結算（使用者 2026-12-04）：控制器放行、DefeatWorkflow、結算、mirror 路由、連跑、設定。"""
from __future__ import annotations

import time
from types import SimpleNamespace

from limbus_auto.config import schema
from limbus_auto.config.schema import Settings
from limbus_auto.dev_run import run_loop
from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.states import TerminationReason as T
from limbus_auto.domain.steps import Act, Finished, Stop, Wait
from limbus_auto.runtime.controller import RunResult
from limbus_auto.workflows.defeat import MAX_WAITS, DefeatWorkflow
from limbus_auto.workflows.mirror import MirrorWorkflow
from limbus_auto.workflows.settlement import SettlementWorkflow
from tests.run_helpers import CountingCapture, Rig, ScriptedSensor

CONFIRM_BOX = (860, 723, 76, 60)


class FakeView:
    """工作流單元測試用：scene、錨點盒、OCR 行（(text, box)）。"""

    def __init__(self, scene="popup", anchors=None, lines=(), hits=None):
        self.scene = scene
        self._a = anchors or {}
        self._lines = [SimpleNamespace(text=t, box=b) for t, b in lines]
        self.obs = SimpleNamespace(scene=scene, evidence={"hits": hits or {}}, candidates=())

    def has(self, a):
        return a in self._a

    def anchor_box(self, a):
        return self._a.get(a)

    def anchor_center(self, a):
        b = self._a.get(a)
        return None if b is None else (b[0] + b[2] / 2, b[1] + b[3] / 2)

    def ocr(self, rect, min_score=0.4):
        return self._lines


class Recorder:
    def __init__(self, handles):
        self.handles_defeat = handles
        self.seen: list[str] = []

    def on_resume(self):
        pass

    def step(self, view):
        self.seen.append(view.scene)
        return Finished("done") if view.scene == "lobby" else Wait("w", 0.1)


class Notifier:
    def __init__(self):
        self.got = []

    def notify(self, title, message):
        self.got.append((title, message))


# ---------------- 控制器 ----------------
def test_controller_without_handles_defeat_still_stops(tmp_path):
    rig = Rig(tmp_path, CountingCapture(), ScriptedSensor([("defeat", {})]))
    res = rig.run(Recorder(False))
    assert res.reason is T.DEFEAT and res.detail == "defeat_scene"


def test_controller_hands_defeat_view_to_workflow_and_notifies_once(tmp_path):
    n = Notifier()
    rig = Rig(tmp_path, CountingCapture(), ScriptedSensor([("defeat", {}), ("defeat", {}), ("lobby", {})]), notifier=n)
    wf = Recorder(True)
    res = rig.run(wf)
    time.sleep(0.2)
    assert res.reason is T.COMPLETED and wf.seen == ["defeat", "defeat", "lobby"]
    assert [m for m in rig.trace.events if m["kind"] == "defeat_detected"].__len__() == 1
    assert [t for t, _ in n.got if "defeat" in t] == ["limbus-auto: defeat"]


# ---------------- DefeatWorkflow ----------------
def test_dead_all_confirm_not_clicked_before_accept_results():
    # 實機 12/04：沒選選項就按 ✓ Confirm 沒反應，被連點到 repeated_action；選 Accept results 之前一律不按
    wf = DefeatWorkflow()
    assert isinstance(wf.step(FakeView("defeat", {"defeat.dead_all_confirm": CONFIRM_BOX})), Wait)
    assert wf.active


def test_live_defeat_popup_selects_accept_then_confirm():
    """實機戰敗彈窗（第 5 層 5/5）＋真 OCR：先點 Accept results 選項，再點 ✓ Confirm；絕不點 Retry Stage。"""
    from tests.live_helpers import live_view

    view = live_view("defeat_popup_01.png")
    assert view.scene == "defeat"
    wf = DefeatWorkflow()
    s1 = wf.step(view)
    assert isinstance(s1, Act) and s1.reason == "defeat:accept_results"
    x, y = s1.point
    assert 950 <= x <= 1400 and 620 <= y <= 660  # "Accept results and return to Stage select" 那行
    s2 = wf.step(view)
    assert isinstance(s2, Act) and s2.reason == "defeat:confirm" and s2.point == view.anchor_center("defeat.dead_all_confirm")
    assert not s2.expect.check(view)  # 彈窗還在＝Confirm 尚未生效
    result = live_view("defeat_result_01.png")  # 之後的 "Defeat" 結果頁（右下 ✓ Confirm）
    assert result.scene == "battle_result"
    s3 = wf.step(result)
    assert isinstance(s3, Act) and s3.reason == "defeat:result_confirm"
    assert s3.point == result.anchor_center("battle.finish_confirm")


def test_defeat_result_page_recognised_when_resuming_mid_flow():
    """中途接手（沒看過戰敗彈窗）：標題 OCR 讀到 Defeat 也點右下 Confirm；mirror 會轉交戰敗流程並標記結算為戰敗。"""
    from tests.live_helpers import live_view

    result = live_view("defeat_result_01.png")
    s = DefeatWorkflow().step(result)
    assert isinstance(s, Act) and s.reason == "defeat:result_confirm"
    wf = MirrorWorkflow(Settings(), until="run_end")
    s2 = wf.step(result)
    assert isinstance(s2, Act) and s2.reason == "defeat:result_confirm" and wf.settlement.defeated


def test_waits_on_defeat_scene_without_confirm_button():
    assert isinstance(DefeatWorkflow().step(FakeView("defeat", {"defeat.dead_all": (0, 0, 34, 179)})), Wait)


def test_clicks_accept_results_line_center():
    wf = DefeatWorkflow()
    wf.active = True
    lines = [("Floor In Progress", (500, 300, 300, 40)), ("Retry Stage", (500, 450, 300, 40)),
             ("Accept Results", (500, 600, 200, 40))]
    step = wf.step(FakeView("popup", lines=lines))
    assert isinstance(step, Act) and step.point == (600.0, 620.0)


def test_never_clicks_retry_line():
    wf = DefeatWorkflow()
    wf.active = True
    only_retry = [("Retry Stage", (500, 450, 300, 40)), ("Retry", (900, 700, 100, 40)),
                  ("Retry Confirm", (900, 800, 100, 40))]
    for _ in range(MAX_WAITS):
        assert isinstance(wf.step(FakeView("popup", lines=only_retry)), Wait)


def test_confirm_only_after_accept_results_selected():
    wf = DefeatWorkflow()
    wf.active = True
    # 沒選過 Accept results：只有 Confirm 也不按（預設選項可能是 Retry Stage）
    assert isinstance(wf.step(FakeView("popup", lines=[("Confirm", (800, 700, 100, 40))])), Wait)
    popup = [("Retry Stage", (500, 450, 300, 40)), ("Accept Results", (500, 600, 200, 40)),
             ("Confirm", (800, 700, 100, 40))]
    s1 = wf.step(FakeView("popup", lines=popup))
    assert isinstance(s1, Act) and s1.point == (600.0, 620.0) and not s1.retryable
    s2 = wf.step(FakeView("popup", lines=popup))  # 選項文字仍在：下一步改按 Confirm，不重按 Accept
    assert isinstance(s2, Act) and s2.point == (850.0, 720.0)
    s3 = wf.step(FakeView("mirror_menu", {"mirror_menu.confirm": (1000, 600, 100, 40)}))
    assert isinstance(s3, Act) and s3.point == (1050.0, 620.0)


def test_accept_results_clicked_at_most_twice_without_confirm():
    wf = DefeatWorkflow()
    wf.active = True
    only_accept = [("Accept Results", (500, 600, 200, 40))]
    steps = [wf.step(FakeView("popup", lines=only_accept)) for _ in range(3)]
    assert [type(x).__name__ for x in steps] == ["Act", "Act", "Wait"]


def test_stops_defeat_unhandled_after_max_waits():
    wf = DefeatWorkflow()
    view = FakeView("lobby")
    steps = [wf.step(view) for _ in range(MAX_WAITS + 1)]
    assert all(isinstance(s, Wait) for s in steps[:-1])
    assert isinstance(steps[-1], Stop) and steps[-1].reason is T.DEFEAT and steps[-1].detail == "defeat_unhandled:lobby"


# ---------------- 結算 ----------------
def test_settlement_claims_without_complete_100_only_when_defeated():
    anchors = {"settle.claim_rewards": (1500, 900, 300, 80)}
    wf = SettlementWorkflow()
    assert isinstance(wf.step(FakeView("settlement", anchors)), Wait)
    wf.defeated = True
    step = wf.step(FakeView("settlement", anchors))
    assert isinstance(step, Act) and step.reason == "settlement:claim_rewards"


# ---------------- mirror ----------------
def test_mirror_routes_defeat_and_finishes_run_end_defeat():
    wf = MirrorWorkflow(Settings(), until="run_end")
    assert wf.handles_defeat
    popup = FakeView("defeat", {"defeat.dead_all_confirm": CONFIRM_BOX},
                     lines=[("Retry Stage", (950, 482, 142, 34)), ("Accept results and return to Stage select", (952, 626, 357, 22))])
    acc = wf.step(popup)
    assert isinstance(acc, Act) and acc.reason == "defeat:accept_results"
    assert wf.settlement.defeated
    conf = wf.step(popup)
    assert isinstance(conf, Act) and conf.reason == "defeat:confirm" and conf.point == (898.0, 753.0)
    wf.settlement.claimed = True
    assert wf.step(FakeView("lobby")) == Finished("run_end_defeat")


def test_mirror_normal_run_end_stays_run_end_done():
    wf = MirrorWorkflow(Settings(), until="run_end")
    wf.settlement.claimed = True
    assert wf.step(FakeView("lobby")) == Finished("run_end_done")


def test_mirror_lunacy_beats_defeat_and_setting_off_disables():
    wf = MirrorWorkflow(Settings(), until="run_end")
    step = wf.step(FakeView("defeat", {"popup.use_lunacy": (0, 0, 10, 10)}))
    assert isinstance(step, Stop) and step.reason is T.RESOURCE_SHORT
    assert not MirrorWorkflow(Settings(defeat_auto_settle=False), until="run_end").handles_defeat
    assert not MirrorWorkflow(Settings(), until="first_battle").handles_defeat


# ---------------- 連跑 ----------------
def test_run_loop_continues_after_run_end_defeat():
    results = [RunResult(T.COMPLETED, "run_end_defeat"), RunResult(T.COMPLETED, "run_end_done")]
    logs = []
    completed, last = run_loop(2, lambda i: results[i - 1], log=logs.append)
    assert completed == 2 and last.detail == "run_end_done"
    assert any("defeat" in ln for ln in logs)


# ---------------- 設定 ----------------
def test_defeat_auto_settle_round_trips_and_defaults_true(tmp_path):
    assert Settings().defeat_auto_settle is True
    s = Settings(defeat_auto_settle=False)
    assert schema.loads(schema.dumps(s)).defeat_auto_settle is False


def test_bridge_validates_defeat_auto_settle_type(tmp_path):
    from tests.unit.test_gui_bridge import make

    b, _, prof = make(tmp_path)
    assert b.save_settings({"defeat_auto_settle": "yes"})["ok"] is False
    assert b.save_settings({"defeat_auto_settle": False})["ok"] is True
    assert schema.load(prof).defeat_auto_settle is False


def test_live_partial_exploration_complete_claims_and_marks_defeat():
    """實機戰敗結算頁（Total Progress 95%，沒有 100% 字樣）：認成 settlement，點 Claim Rewards，記為戰敗結算。"""
    from tests.live_helpers import live_view

    view = live_view("settle_defeat_95_01.png")
    assert view.scene == "settlement"
    wf = MirrorWorkflow(Settings(), until="run_end")
    step = wf.step(view)
    assert isinstance(step, Act) and step.reason == "settlement:claim_rewards"
    assert wf.settlement.defeated
    wf.settlement.claimed = True
    assert wf.step(FakeView("lobby")) == Finished("run_end_defeat")


def test_battle_effect_false_defeat_is_not_defeat_and_is_retracted():
    """live 12/04 r3：戰鬥中特效讓鍊條範本單獨命中（0.805）→ 誤入戰敗流程、卡在選技能畫面停下。
    現在：鍊條＋Confirm 都要命中才算；萬一誤入，還沒按過戰敗按鈕就回到戰鬥 → 撤回，照常打。"""
    from tests.live_helpers import live_view
    from limbus_auto.runtime.controller import is_defeat

    assert not is_defeat(live_view("battle_false_defeat_01.png"))
    wf = MirrorWorkflow(Settings(), until="run_end")
    wf.defeat.active = True
    wf.settlement.defeated = True
    step = wf.step(FakeView("battle_select", {"battle.turn": (20, 95, 47, 33)}))
    assert not wf.defeat.active and not wf.settlement.defeated
    assert not (isinstance(step, Stop) and step.reason is T.DEFEAT)
