"""腳本化畫面序列：以假感測器驗證工作流的 intent 序列與停止行為（不載 OCR／範本）。"""
from __future__ import annotations

import threading
import time

from limbus_auto.config.schema import Settings
from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.states import TerminationReason as T
from limbus_auto.domain.steps import Act, Expect, Wait
from limbus_auto.workflows.mirror import MirrorWorkflow
from tests.run_helpers import BLACK, CountingCapture, Rig, ScriptedSensor, keys, with_team_highlight

DRIVE = (1386, 879, 110, 65)
CONFIRM = (1488, 822, 127, 36)
CARD = (100, 300, 28, 149)


def near(a, b, tol=1.0):
    return abs(a[0] - b[0]) <= tol and abs(a[1] - b[1]) <= tol


def battle_select(card=False):
    anchors = {"battle.turn": (19, 94, 47, 33)}
    if card:
        anchors["battle.win_rate_card"] = CARD
    return ("battle_select", anchors)


FULL_RUN = [
    ("lobby", {"lobby.drive": DRIVE}),
    ("md_entry", {"md_entry.mirror_dungeons": (549, 261, 180, 64)}),
    ("md_entry", {"md_entry.enter": (1510, 666, 229, 80)}),
    ("md_entry", {"md_entry.enter_mirror": (1025, 660, 82, 56)}),
    ("team_select", {"team.select_confirm": (1595, 816, 208, 48)}),
    ("team_select", {"team.select_confirm": (1595, 816, 208, 48)}),
    ("init_gift", {"init_gift.charge": (678, 502, 113, 41), "init_gift.tremor": (674, 194, 121, 39),
                   "init_gift.confirm": CONFIRM}),
    ("init_gift", {"init_gift.charge": (678, 502, 113, 41), "init_gift.confirm": CONFIRM}),
    ("init_gift", {"init_gift.confirm": CONFIRM}),
    battle_select(card=False),
    battle_select(card=True),
    ("battle_active", {"battle.pause": (1692, 0, 84, 83)}),
    ("battle_active", {"battle.pause": (1692, 0, 84, 83)}),
    ("map", {"map.legend": (1781, 90, 58, 44)}),
]


# FULL_RUN 第 5、6 次截圖是選隊頁：點之前選在第 1 隊，點之後第 2 隊亮橘框
TEAM_IMAGES = {5: with_team_highlight(BLACK, 1), 6: with_team_highlight(BLACK, 2)}


def make(tmp_path, script, images=None, **kw):
    sensor = ScriptedSensor(script)
    capture = CountingCapture(images=TEAM_IMAGES if images is None else images)
    return Rig(tmp_path, capture, sensor, **kw), sensor


def test_full_run_sends_expected_intents_and_finishes_after_first_battle(tmp_path):
    rig, _ = make(tmp_path, FULL_RUN)
    res = rig.run(MirrorWorkflow(Settings(team_slot=2)))
    assert res.reason is T.COMPLETED and res.detail == "first_battle_done"
    assert near(rig.sent[0][1], (1441, 911.5))  # lobby.drive 中心
    assert [c[0] for c in rig.sent] == ["click"] * 9 + ["key", "key"]
    assert keys(rig) == ["p", "enter"]


def test_team_slot_click_precedes_team_confirm_and_follows_profile_slot(tmp_path):
    rig, _ = make(tmp_path, FULL_RUN)
    rig.run(MirrorWorkflow(Settings(team_slot=2)))
    slot_click, confirm_click = rig.sent[4][1], rig.sent[5][1]
    assert near(slot_click, (190, 520))  # slot 2 = TEAMS #1 往下一格（live 校正）
    assert near(confirm_click, (1699, 840))  # team.select_confirm 中心


def test_team_confirm_is_never_clicked_while_another_slot_stays_selected(tmp_path):
    # 實機 bug：點錯位置後畫面仍是 TEAMS #1，舊流程照樣 Confirm → 用第 1 隊開打
    stuck = with_team_highlight(BLACK, 1)
    rig, _ = make(tmp_path, FULL_RUN[:5] + [FULL_RUN[4]] * 3, images={n: stuck for n in range(5, 9)})
    res = rig.run(MirrorWorkflow(Settings(team_slot=2)))
    assert res.reason is T.UNKNOWN and res.detail == "team_slot_not_selected:want=2,selected=1"
    team_clicks = rig.sent[4:]
    assert len(team_clicks) == 2 and all(near(p, (190, 520)) for _, p in team_clicks)


def test_team_already_selected_confirms_without_clicking_the_slot(tmp_path):
    rig, _ = make(tmp_path, FULL_RUN, images={5: with_team_highlight(BLACK, 2)})
    rig.run(MirrorWorkflow(Settings(team_slot=2)))
    assert near(rig.sent[4][1], (1699, 840))  # 第一個選隊動作就是 Confirm


def test_selected_team_slot_reads_live_highlight():
    from limbus_auto.imaging.context import FrameContext
    from limbus_auto.imaging.frame_source import frame_from_image
    from limbus_auto.imaging.imageio import read_image
    from limbus_auto.workflows.entry import selected_team_slot
    from tests.live_helpers import LIVE

    img = read_image(LIVE / "team_select_01.png")
    assert selected_team_slot(FrameContext(frame_from_image(img)).base) == 1
    assert selected_team_slot(BLACK) is None


def test_init_gift_picks_charge_over_tremor_and_confirms_last(tmp_path):
    rig, _ = make(tmp_path, FULL_RUN)
    rig.run(MirrorWorkflow(Settings(team_slot=2)))
    group, gift, confirm = rig.sent[6][1], rig.sent[7][1], rig.sent[8][1]
    assert near(group, (734.5, 522.5))  # charge 中心，不是 tremor
    assert near(gift, (1551.5, 840 - 490))  # 確認鈕上方第一列
    assert near(confirm, (1551.5, 840))


def test_p_is_pressed_and_verified_before_enter(tmp_path):
    rig, _ = make(tmp_path, FULL_RUN)
    rig.run(MirrorWorkflow())
    assert keys(rig) == ["p", "enter"]
    # Enter 只在「看到勝率已選中」的幀之後送出
    acts = [e for e in rig.trace.events if e["kind"] == "act"]
    assert [a["key"] for a in acts if a["act_kind"] == "key"] == ["p", "enter"]


def test_enter_not_sent_when_win_rate_never_selected(tmp_path):
    rig, _ = make(tmp_path, [battle_select(card=False)])
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.UNKNOWN and res.detail == "win_rate_not_selected"
    assert "enter" not in keys(rig)
    # P 兩次沒反應 → 滑鼠點兩下（使用者：卡住先用滑鼠點幾下）→ 再 P 兩次 → 停
    assert [c[0] for c in rig.sent] == ["key", "key", "click", "click", "key", "key"]
    assert keys(rig) == ["p", "p", "p", "p"]


def test_stops_unknown_when_enter_is_never_accepted(tmp_path):
    rig, _ = make(tmp_path, [battle_select(card=False), battle_select(card=True)])
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.UNKNOWN and res.detail == "enter_not_accepted"
    # Enter 沒開打 → 滑鼠點兩下 → 重按 P → Enter（live run 6/7，使用者建議），最多 3 輪
    assert keys(rig) == ["p", "enter", "p", "enter", "p", "enter"]
    kinds = [c[0] for c in rig.sent]
    assert kinds == ["key", "key", "click", "click", "key", "key", "click", "click", "key", "key"]
    assert all(c[1] == (170.0, 840.0) for c in rig.sent if c[0] == "click")


def test_defeat_after_enter_stops_without_any_further_input(tmp_path):
    script = [battle_select(False), battle_select(True), ("defeat", {"defeat.dead_all_confirm": (860, 723, 76, 60)})]
    rig, _ = make(tmp_path, script)
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.DEFEAT
    assert keys(rig) == ["p", "enter"]
    assert [c[0] for c in rig.sent] == ["key", "key"]  # 戰敗後沒有任何點擊
    assert rig.input.halted == 1 and rig.cancel.cancelled


def test_defeat_on_first_frame_sends_nothing(tmp_path):
    rig, _ = make(tmp_path, [("defeat", {"defeat.dead_all": (0, 0, 34, 179)})])
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.DEFEAT and rig.sent == []


def test_defeat_hidden_under_popup_priority_still_stops(tmp_path):
    from limbus_auto.domain.models import Candidate, FrameRef, Observation

    class Sensor(ScriptedSensor):
        def observe(self, ctx):
            ref = FrameRef(ctx.frame.frame_id, 0)
            return Observation(ref, "battle_select", (Candidate("defeat", "popup", confidence=0.7),),
                               {"hits": {"battle_select": [], "defeat": []}, "ambiguous": True})

    rig = Rig(tmp_path, CountingCapture(), Sensor([("x", {})]))
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.DEFEAT and rig.sent == []


def test_defeat_during_battle_animation_stops(tmp_path):
    script = [("battle_active", {}), ("battle_active", {}), ("defeat", {})]
    rig, _ = make(tmp_path, script)
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.DEFEAT and rig.sent == []


def test_unknown_scene_waits_then_stops_unknown_without_input(tmp_path):
    rig, _ = make(tmp_path, [("unknown", {})])
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.UNKNOWN and res.detail.startswith("scene_timeout:unknown")
    assert rig.sent == []
    assert res.dump_dir is not None and (res.dump_dir / "events.jsonl").exists()


def test_not_implemented_scene_stops_with_scene_name(tmp_path):
    script = FULL_RUN[:9] + [("mystery", {"shop.leave": (1733, 97, 95, 95)})]
    rig, _ = make(tmp_path, script)
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.UNKNOWN and res.detail == "not_implemented:mystery"


def test_continue_branch_clicks_resume_instead_of_enter(tmp_path):
    script = [
        ("md_entry", {"md_entry.resume": (748, 525, 443, 74), "md_entry.enter": (1510, 666, 229, 80)}),
        ("mystery", {"shop.leave": (1781, 90, 58, 44)}),
    ]
    rig, _ = make(tmp_path, script)
    res = rig.run(MirrorWorkflow())
    assert near(rig.sent[0][1], (969.5, 562))
    assert res.detail == "not_implemented:mystery"


def test_loading_is_waited_through(tmp_path):
    script = [("lobby", {"lobby.drive": DRIVE}), ("loading", {}), ("loading", {}),
              ("md_entry", {"md_entry.mirror_dungeons": (549, 261, 180, 64)}),
              ("map", {})]
    rig, _ = make(tmp_path, script)
    rig.run(MirrorWorkflow())
    assert len(rig.sent) == 2  # drive、mirror_dungeons；loading 期間不送輸入


def test_postcondition_failure_on_non_retryable_stops(tmp_path):
    class W:
        def step(self, view):
            return Act(ActionKind.CLICK, "x", Expect(scenes=frozenset({"never"}), timeout=1.0, description="to_never"),
                       point=(10.0, 10.0))

        def on_resume(self):
            pass

    rig, _ = make(tmp_path, [("lobby", {})])
    res = rig.run(W())
    assert res.reason is T.UNKNOWN and res.detail == "postcondition_failed:to_never"
    assert len(rig.sent) == 1


def test_repeated_same_action_in_same_scene_stops(tmp_path):
    class W:
        def step(self, view):
            return Act(ActionKind.CLICK, "x", Expect(), point=(10.0, 10.0), retryable=True)

        def on_resume(self):
            pass

    rig, _ = make(tmp_path, [("lobby", {})])
    res = rig.run(W())
    assert res.reason is T.UNKNOWN and res.detail.startswith("repeated_action")
    assert len(rig.sent) == 3  # 第 4 次被擋下


def test_scene_ping_pong_stops_as_short_loop(tmp_path):
    script = [("lobby", {"lobby.drive": DRIVE}), ("md_entry", {"md_entry.mirror_dungeons": (549, 261, 180, 64)})] * 6
    rig, _ = make(tmp_path, script)
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.UNKNOWN and res.detail.startswith("scene_loop")


def test_battle_turns_cycling_between_select_and_active_are_not_a_loop(tmp_path):
    script = [battle_select(False), battle_select(True), ("battle_active", {})] * 4 + [("map", {})]
    rig, _ = make(tmp_path, script)
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.COMPLETED
    assert keys(rig) == ["p", "enter"] * 4


def test_capture_exhausted_stops_unknown(tmp_path):
    from limbus_auto.platform.windows.capture import CaptureResult

    class Dead:
        def capture(self):
            return CaptureResult(False, None, "exhausted")

    rig = Rig(tmp_path, Dead(), ScriptedSensor([("lobby", {})]))
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.UNKNOWN and res.detail == "capture_failed:exhausted"


# ---------------- 暫停／恢復 ----------------
class StubFlow:
    def __init__(self):
        self.resumed = 0

    def step(self, view):
        return Act(ActionKind.CLICK, "x", Expect(), point=(float(len(view.scene) + 5), 5.0), retryable=True)

    def on_resume(self):
        self.resumed += 1


def test_takeover_pauses_releases_input_and_resume_reobserves(tmp_path):
    calls = {"n": 0}
    rig_box = {}

    def sleeper(rig):
        def s(seconds, cancel):
            calls["n"] += 1
            if calls["n"] == 1:
                rig.controller.pause.takeover()  # 第一個動作送出後、驗證等待時使用者動了滑鼠
            if rig.controller.pause.paused and calls["n"] == 5:
                rig_box["captures_while_paused"] = rig.capture.count
                rig.controller.pause.resume()
            return rig.vsleep(seconds, cancel)
        return s

    sensor = ScriptedSensor([("lobby", {}), ("md_entry", {}), ("map", {})])
    rig = Rig(tmp_path, CountingCapture(), sensor, sleeper=sleeper)
    flow = StubFlow()
    sent_when_paused = {}

    # 恢復前記下已送出數量
    orig_resume = rig.controller.pause.resume

    def resume_and_record():
        sent_when_paused["n"] = len(rig.sent)
        orig_resume()

    rig.controller.pause.resume = resume_and_record
    res = rig.run(flow)
    assert rig.input.released >= 1
    assert sent_when_paused["n"] == 1  # 暫停期間沒有再送任何動作
    assert rig_box["captures_while_paused"] == 1  # 暫停期間沒有截圖
    assert flow.resumed == 1
    assert res.reason is T.UNKNOWN  # StubFlow 重複動作最終被擋下，但恢復後有重新觀察
    assert sensor.observed[:2] == ["lobby", "md_entry"]  # 恢復後重新觀察，而非沿用中斷前的畫面


def test_pause_stays_until_external_resume(tmp_path):
    def sleeper(rig):
        n = {"n": 0}

        def s(seconds, cancel):
            n["n"] += 1
            if n["n"] == 1:
                rig.controller.pause.takeover()
            if n["n"] == 50:
                cancel.cancel("test_end")
            return rig.vsleep(seconds, cancel)
        return s

    rig = Rig(tmp_path, CountingCapture(), ScriptedSensor([("lobby", {})]), sleeper=sleeper)
    res = rig.run(StubFlow())
    assert res.reason is T.USER_STOPPED
    assert rig.controller.pause.paused  # 沒有任何內部機制自動恢復
    assert len(rig.sent) == 1


# ---------------- 取消與停止順序 ----------------
def test_cancel_during_wait_takes_effect_immediately(tmp_path):
    from limbus_auto.runtime.controller import real_sleeper

    class WaitFlow:
        def step(self, view):
            return Wait("long", 60.0)

        def on_resume(self):
            pass

    rig = Rig(tmp_path, CountingCapture(), ScriptedSensor([("battle_active", {})]),
              sleeper=lambda rig: real_sleeper)
    threading.Timer(0.2, lambda: rig.cancel.cancel("user_stopped")).start()
    t0 = time.monotonic()
    res = rig.run(WaitFlow())
    assert time.monotonic() - t0 < 3.0
    assert res.reason is T.USER_STOPPED


def test_stop_order_is_halt_then_dump_then_notify(tmp_path):
    order = []

    class Notifier:
        def notify(self, title, message):
            order.append("notify")
            raise RuntimeError("toast broken")  # 通知失敗不影響停止

    rig, _ = make(tmp_path, [("defeat", {})], notifier=Notifier())
    orig_halt, orig_dump = rig.input.halt, rig.trace.dump
    rig.input.halt = lambda: (order.append("halt"), orig_halt())[1]
    rig.trace.dump = lambda reason: (order.append("dump"), orig_dump(reason))[1]
    res = rig.run(MirrorWorkflow())
    time.sleep(0.2)
    assert res.reason is T.DEFEAT
    assert order == ["halt", "dump", "notify"]


def test_dump_failure_does_not_block_stop(tmp_path):
    rig, _ = make(tmp_path, [("defeat", {})])

    def boom(reason):
        raise OSError("disk full")

    rig.trace.dump = boom
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.DEFEAT and res.dump_dir is None and rig.input.halted == 1


def test_max_acts_ends_run_without_verifying(tmp_path):
    from limbus_auto.runtime.controller import ControllerConfig

    rig, _ = make(tmp_path, FULL_RUN, config=ControllerConfig(max_acts=1))
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.COMPLETED and res.detail == "max_acts_reached"
    assert len(rig.sent) == 1 and rig.capture.count == 1


def test_enter_mirror_confirm_dialog_detected_as_mirror_menu_is_clicked(tmp_path):
    # 實機：進場確認框同時命中 mirror_menu.confirm 與 md_entry.enter_mirror，場景判成 mirror_menu
    script = [("mirror_menu", {"md_entry.enter_mirror": (1025, 660, 82, 56)}), ("team_select", {})]
    rig, _ = make(tmp_path, script)
    rig.run(MirrorWorkflow(Settings(team_slot=2)))
    assert rig.sent[0][0] == "click" and near(rig.sent[0][1], (1066, 688))


def test_mirror_menu_without_enter_evidence_is_not_clicked(tmp_path):
    rig, _ = make(tmp_path, [("mirror_menu", {"mirror_menu.forfeit": (900, 600, 100, 40)})])
    res = rig.run(MirrorWorkflow())
    assert res.detail == "not_implemented:mirror_menu" and rig.sent == []


def test_gift_get_confirm_is_clicked_and_init_gift_afterglow_is_waited_out(tmp_path):
    script = [("gift_get", {"gift.get_confirm": (800, 760, 150, 40)}),
              ("init_gift", {"init_gift.confirm": CONFIRM}),  # 轉場殘影：不可再點
              ("mystery", {"shop.leave": (1733, 97, 95, 95)})]
    rig, _ = make(tmp_path, script)
    res = rig.run(MirrorWorkflow())
    assert len(rig.sent) == 1 and near(rig.sent[0][1], (875, 780))
    assert res.detail == "not_implemented:mystery"


def test_theme_pack_drags_leftmost_card_downward_and_leaves_refresh_alone(tmp_path):
    from limbus_auto.workflows.theme_pack import MAX_NAME_WAITS

    # 卡名一直讀不到（假感測器沒有 OCR）：等滿 MAX_NAME_WAITS 次才退回最左卡
    pack = ("theme_pack", {"theme_pack.feature": (1733, 97, 95, 95)})
    script = [pack] * (MAX_NAME_WAITS + 1) + [("mystery", {"shop.leave": (1781, 90, 58, 44)})]
    rig, _ = make(tmp_path, script)
    res = rig.run(MirrorWorkflow(Settings(theme_blacklist=[])))  # 有黑名單時讀不到卡名會停下（另有測試）
    drags = [c for c in rig.sent if c[0] == "drag"]
    assert len(drags) == 1 and len(rig.sent) == 1
    _, start, end, _dur = drags[0]
    assert start == (640, 530) and end == (640, 880)
    assert res.detail == "not_implemented:mystery"


def test_pick_pack_prefers_whitelist_and_skips_blacklist():
    from limbus_auto.workflows.theme_pack import pick_pack

    assert pick_pack(None, [], [])[0] == 0
    assert pick_pack(["A", "B", "C"], ["C"], [])[0] == 2
    assert pick_pack(["A", "B", "C"], [], ["A"])[0] == 1
    assert pick_pack(["A", "B"], [], ["a", "b"])[0] is None


def test_reward_card_falls_back_to_first_card_when_unreadable_then_confirms_and_never_cancels(tmp_path):
    # 沒有 OCR 文字：先等卡片穩定（動畫），仍讀不到就退回第一張
    script = [("reward_card", {"reward.select_card": (400, 100, 400, 50)})] * 14 + [("mystery", {"shop.leave": (1, 1, 10, 10)})]
    rig, _ = make(tmp_path, script)
    res = rig.run(MirrorWorkflow())
    assert [c[1] for c in rig.sent] == [(830, 430), (1208, 793)]
    assert res.detail == "not_implemented:mystery"


def test_act_delay_sleeps_a_random_pause_after_every_action(tmp_path):
    from limbus_auto.runtime.controller import ControllerConfig

    base, _ = make(tmp_path / "a", FULL_RUN)
    base.run(MirrorWorkflow(Settings(team_slot=2)))
    paced, _ = make(tmp_path / "b", FULL_RUN, config=ControllerConfig(act_delay=(0.5, 1.3), seed=7))
    paced.run(MirrorWorkflow(Settings(team_slot=2)))
    assert len(paced.sent) == len(base.sent)
    assert paced.sleeps - base.sleeps == len(paced.sent)  # 每個動作多一次停頓


def test_starlight_picks_top_row_left_to_right_before_enter():
    from limbus_auto.workflows.entry import EntryWorkflow
    from tests.live_helpers import live_view

    wf, view = EntryWorkflow(2, [1, 2, 3, 4]), live_view("starlight_01.png")
    steps = [wf.step(view) for _ in range(5)]
    assert [s.reason for s in steps] == [f"starlight:pick_{n}" for n in (1, 2, 3, 4)] + ["starlight:starlight.enter"]
    assert [round(s.point[0]) for s in steps[:4]] == [344, 643, 939, 1236]
    assert all(s.point[1] == 400.0 for s in steps[:4])


def test_server_error_popup_clicks_retry_then_stops_if_it_persists():
    # live 12/04：商店購買時跳「A server error has occurred」，舊流程當成離開確認框等到停止
    from limbus_auto.domain.steps import Stop
    from tests.live_helpers import live_view_ocr

    view = live_view_ocr("popup_server_error_01.png", {})
    wf = MirrorWorkflow(Settings(), until="run_end")
    steps = [wf.step(view) for _ in range(4)]
    assert all(isinstance(s, Act) and s.reason.startswith("server_error:retry") for s in steps[:3])
    x, y = steps[0].point
    assert 1000 < x < 1250 and 650 < y < 750  # 右邊的 Retry，不是左邊的 Close
    assert isinstance(steps[3], Stop) and "server_error_persists" in steps[3].detail


def test_start_plate_marks_win_rate_selected_for_seven_sinners():
    # live 12/04：7 人隊伍時技能卡條範本認不到，又按一次 P 反而取消選擇（P 是開關）→ 改看 START 牌子
    from limbus_auto.workflows.battle import win_rate_selected
    from tests.live_helpers import live_view_ocr

    assert win_rate_selected(live_view_ocr("battle_selected_7_01.png", {}))
    assert not win_rate_selected(live_view_ocr("battle_unselected_7_01.png", {}))
