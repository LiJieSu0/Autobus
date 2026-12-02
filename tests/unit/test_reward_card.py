from limbus_auto.config.schema import Settings
from limbus_auto.domain.steps import Act, Wait
from limbus_auto.imaging.ocr import OcrLine
from limbus_auto.workflows.reward_card import BODY_ROI, RewardCardWorkflow, classify_text, pick_card
from tests.live_helpers import live_view_ocr

PREF = ["ego_gift", "cost", "ego_resource", "other"]
LIVE_LINES = [("E.G.OResource+8for", (723, 558, 222, 19)), ("2oftheleast-owned", (730, 585, 207, 18)),
              ("Gain90~135Cost", (1051, 584, 181, 19)), ("Affinities", (790, 611, 87, 19))]


def lines(raw):
    return [OcrLine(t, b, 0.95) for t, b in raw]


def test_classify_text_recognises_card_kinds_without_spaces():
    assert classify_text("E.G.OResource+8for") == "ego_resource"
    assert classify_text("Gain90~135Cost") == "cost"
    assert classify_text("E.G.O Gift for the next") == "ego_gift"
    assert classify_text("Heal all") == "other"


def test_pick_card_prefers_cost_over_ego_resource_by_default_order():
    idx, why = pick_card(lines(LIVE_LINES), PREF)
    assert idx == 1 and "cost" in why


def test_pick_card_follows_custom_preference():
    assert pick_card(lines(LIVE_LINES), ["ego_resource", "cost"])[0] == 0


def test_pick_card_falls_back_to_first_when_nothing_read():
    idx, why = pick_card([], PREF)
    assert idx == 0 and why.startswith("fallback")


def test_workflow_clicks_second_card_for_cost():
    wf = RewardCardWorkflow(Settings())
    view = live_view_ocr("reward_card_02.png", {tuple(BODY_ROI): LIVE_LINES})
    assert isinstance(wf.step(view), Wait)  # 第一次讀只記錄（動畫穩定後才決定）
    step = wf.step(view)
    assert isinstance(step, Act) and abs(step.point[0] - 1140) < 2


def test_settings_reject_unknown_reward_card_kind():
    import pytest
    from limbus_auto.config.schema import ConfigError, validate

    with pytest.raises(ConfigError):
        validate(Settings(reward_card_preference=["ego_gift", "bogus"]))
