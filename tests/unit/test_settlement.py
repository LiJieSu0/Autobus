from limbus_auto.config.schema import Settings
from limbus_auto.domain.states import TerminationReason
from limbus_auto.domain.steps import Act, Finished, Stop, Wait
from limbus_auto.workflows.mirror import MirrorWorkflow
from limbus_auto.workflows.settlement import SettlementWorkflow
from tests.live_helpers import live_view


def test_victory_screen_clicks_confirm_not_accept_results():
    step = SettlementWorkflow().step(live_view("settlement_victory_01.png"))
    assert isinstance(step, Act) and step.reason == "settlement:victory_confirm"
    assert abs(step.point[0] - 1612) < 15 and abs(step.point[1] - 853) < 15


def test_exploration_complete_clicks_claim_rewards():
    step = SettlementWorkflow().step(live_view("settlement_exploration_complete_01.png"))
    assert isinstance(step, Act) and step.reason == "settlement:claim_rewards"


def test_reward_dialog_claims_with_enkephalin_never_give_up():
    wf = SettlementWorkflow()
    step = wf.step(live_view("settlement_reward_dialog_01.png"))
    assert isinstance(step, Act) and "enkephalin" in step.reason
    assert abs(step.point[0] - 1224) < 15 and abs(step.point[1] - 815) < 15  # Claim ✓ 在右，Give Up ✗ 在左 x≈470
    assert wf.claim_started


def test_pass_level_up_popup_is_the_claim_success_evidence():
    wf = SettlementWorkflow()
    assert not wf.claimed
    step = wf.step(live_view("settlement_pass_level_up_01.png"))
    assert isinstance(step, Act) and wf.claimed


def test_claim_confirm_dialog_waits_for_stable_position_then_clicks_confirm():
    wf = SettlementWorkflow()
    wf.claim_started = True
    view = live_view("settlement_claim_confirm_01.png")
    assert isinstance(wf.confirm_claim(view), Wait)
    step = wf.confirm_claim(view)
    assert isinstance(step, Act) and abs(step.point[0] - 1088) < 8


def test_mirror_routes_claim_confirm_dialog_only_after_claim_was_clicked():
    wf = MirrorWorkflow(Settings(), until="run_end")
    view = live_view("settlement_claim_confirm_01.png")
    first = wf.step(view)  # 還沒點過 Claim：不是結算的確認框 → 不可由結算處理
    assert not (isinstance(first, Act) and first.reason == "settlement:claim_confirm")
    wf.settlement.claim_started = True
    wf.step(view)
    step = wf.step(view)
    assert isinstance(step, Act) and step.reason == "settlement:claim_confirm"


def test_unrecognised_settlement_page_waits_then_stops():
    wf = SettlementWorkflow()
    view = live_view("lobby_01.png")
    steps = [wf.step(view) for _ in range(20)]
    assert isinstance(steps[0], Wait) and isinstance(steps[-1], Stop)


def test_run_end_finishes_only_after_claim_evidence_and_back_in_lobby():
    wf = MirrorWorkflow(Settings(), until="run_end")
    lobby = live_view("lobby_01.png")
    assert not isinstance(wf.step(lobby), Finished)  # 沒有領取證據：不算一輪
    wf.settlement.claimed = True
    done = wf.step(lobby)
    assert isinstance(done, Finished) and done.detail == "run_end_done"


def test_lunacy_popup_stops_with_resource_short(monkeypatch):
    wf = SettlementWorkflow()
    view = live_view("settlement_reward_dialog_01.png")
    monkeypatch.setattr(type(view), "has", lambda self, a: a == "popup.use_lunacy")
    step = wf.step(view)
    assert isinstance(step, Stop) and step.reason is TerminationReason.RESOURCE_SHORT


def test_lunacy_popup_stops_the_mirror_whatever_the_scene(monkeypatch):
    # Codex 審查 #4：彈窗被判成商店／鏡牢選單時也不能走到通用 Confirm
    from limbus_auto.workflows.mirror import MirrorWorkflow

    view = live_view("shop_leave_confirm_01.png")
    monkeypatch.setattr(type(view), "has", lambda self, a: a in ("popup.use_lunacy", "shop.leave"))
    step = MirrorWorkflow(until="run_end").step(view)
    assert isinstance(step, Stop) and step.reason is TerminationReason.RESOURCE_SHORT
