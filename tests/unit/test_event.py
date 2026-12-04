from limbus_auto.domain.steps import Act, Stop, Wait
from limbus_auto.perception.event import CHOICES_ROI, EventOption, find_event, parse_desc, read_options
from limbus_auto.workflows.event import EventWorkflow, choose_option
from tests.live_helpers import live_view_ocr

W = {"charge": 3, "tremor": 2, "bleed": 1, "other": 0}

# live 2026-12-02 Choices 清單的 OCR（事件 Tango 不在 catalog）
CHOICE_LINES = [
    ("Alert it truthfully.", (1100, 296, 240, 32)),
    ("Gain a Bleed E.G.O Gift depending on the result of the", (1100, 335, 538, 24)),
    ("followingchoice", (1099, 364, 165, 24)),
    ("You saw nothing.", (1098, 506, 233, 34)),
    ("Select to gain aKeywordlessE.G.O Gift", (1099, 545, 396, 25)),
    ("Give a few subtle hints.", (1101, 707, 324, 27)),
    ("Selectfora50%chancetogainaKeywordlessE.G.OGift.", (1101, 742, 576, 22)),
]


def opt(title, desc, y=0):
    p = parse_desc(desc)
    return EventOption(title, desc, (1390.0, y), p["judged"], p["rate"], p["keyword"], p["gains"], p["negative"])


def test_read_options_groups_lines_into_three_cards():
    view = live_view_ocr("event_choices_01.png", {tuple(CHOICES_ROI): CHOICE_LINES})
    opts = read_options(view)
    assert [o.title for o in opts] == ["Alert it truthfully.", "You saw nothing.", "Give a few subtle hints."]
    assert opts[2].rate == 50.0 and opts[1].keyword == "keywordless" and not opts[1].judged
    assert opts[0].judged and opts[0].keyword == "bleed"


def test_unjudged_positive_beats_judged_keyword_gift():
    opts = [opt("a", "Gain a Bleed E.G.O Gift depending on the result of the following choice"),
            opt("b", "Select to gain a Keywordless E.G.O Gift"),
            opt("c", "Select for a 50% chance to gain a Keywordless E.G.O Gift")]
    assert choose_option(opts, None, W)[0] == 1


def test_keyword_gift_chosen_when_no_unjudged_positive():
    opts = [opt("a", "Advantage check. Pass to gain a Charge E.G.O Gift."), opt("b", "No particular effect")]
    idx, why = choose_option(opts, None, W)
    assert idx == 0 and why.startswith("keyword_gift")


def test_highest_success_rate_when_only_judged_options():
    opts = [opt("a", "Select for a 30% chance to gain a Keywordless E.G.O Gift"),
            opt("b", "Select for a 80% chance to gain a Keywordless E.G.O Gift")]
    assert choose_option(opts, None, W)[0] == 1


def test_override_by_title_beats_everything():
    opts = [opt("Take it", "Select to gain a Charge E.G.O Gift"), opt("Leave it", "No particular effect")]
    assert choose_option(opts, None, W, override="leave it")[0] == 1


def test_avoids_negative_option_as_last_resort():
    opts = [opt("a", "Lose 30 HP"), opt("b", "No particular effect")]
    assert choose_option(opts, None, W)[0] == 1


def test_find_event_matches_catalog_by_visible_option_titles():
    ev, hits = find_event(["Gobble up the stew.", "Take the cauldron.", "Take the hearthflame."])
    assert ev is not None and ev["id"] == "basilisoup" and hits == 3


def test_find_event_returns_none_for_unknown_titles():
    assert find_event(["Alert it truthfully.", "You saw nothing."])[0] is None


def test_workflow_clicks_chosen_option_and_counts_catalog_miss():
    wf = EventWorkflow()
    view = live_view_ocr("event_choices_01.png", {tuple(CHOICES_ROI): CHOICE_LINES})
    step = wf.step(view)
    assert isinstance(step, Act) and abs(step.point[1] - 536) < 5 and wf.catalog_misses == 1


def test_workflow_skips_story_page_then_waits():
    wf = EventWorkflow()
    view = live_view_ocr("event_story_01.png", {})
    assert isinstance(wf.step(view), Act)
    assert isinstance(wf.step(view), Wait)


def test_workflow_stops_unknown_event_when_no_option_text_readable():
    step = EventWorkflow().step(live_view_ocr("event_choices_01.png", {}))
    assert isinstance(step, Stop) and step.detail.startswith("unknown_event")


def test_sinner_rates_read_labels_and_very_high_beats_high_substring():
    from limbus_auto.perception.event import best_sinner, read_sinner_rates
    from tests.live_helpers import live_view

    rates = read_sinner_rates(live_view("event_check_01.png"))
    assert len(rates) == 12
    assert [r.level for r in rates].count("very_low") == 2 and rates[1].level == "very_low"
    best = best_sinner(rates)
    assert best.level == "very_high" and best.center_x < 130  # 同級取最左


def test_check_page_clicks_best_sinner_portrait_then_commence_is_clicked():
    wf = EventWorkflow()
    step = wf.step(live_view_ocr("event_check_01.png", {}))
    assert isinstance(step, Act) and step.point[1] > 950 and step.point[0] < 130
    commence = wf.step(live_view_ocr("event_commence_01.png", {}))
    assert isinstance(commence, Act) and "commence" in commence.reason


def test_result_page_without_continue_clicks_the_result_box():
    # live run 8（自動工廠戰中事件）：結果文字停住、SKIP 灰、沒有 Continue → 舊流程 scene_timeout
    from tests.live_helpers import live_view

    view = live_view("event_result_text_wait_01.png")
    assert view.scene == "event" and view.has("event.result_title") and not view.has("event.skip")
    step = EventWorkflow().step(view)
    assert step.reason == "event:result_text_click" and abs(step.point[0] - 1406) < 1 and step.point[1] == 640.0


def test_result_click_budget_resets_on_every_new_page():
    # live run 9：自動工廠的 Yes/No 連續 5 題，每題都要點結果框；舊版整個事件共用 4 次額度 → event_result_stuck
    from limbus_auto.workflows.event import MAX_RESULT_CLICKS
    from tests.live_helpers import live_view

    wf = EventWorkflow()
    wait, choices = live_view("event_result_text_wait_01.png"), live_view("event_choices_01.png")
    for _ in range(3):  # 每題：結果框點滿額度 → 下一頁（選項）→ 額度重算
        for _ in range(MAX_RESULT_CLICKS):
            assert wf.step(wait).reason == "event:result_text_click"
        wf.step(choices)
    assert wf.step(wait).reason == "event:result_text_click"


def test_consecutive_result_clicks_use_different_points():
    # live run 10：結果文字分好幾段，同一點連點 3 次被進度監控判成 repeated_action
    from tests.live_helpers import live_view

    wf, wait = EventWorkflow(), live_view("event_result_text_wait_01.png")
    points = [wf.step(wait).point for _ in range(4)]
    assert len(set(points)) == 4


def test_mixed_gain_and_damage_is_not_a_sure_positive():
    # Codex 審查 #15：收益＋受傷的選項不能當成「無判定正面」優先選
    from limbus_auto.perception.event import parse_desc

    mixed = parse_desc("Gain 1 random E.G.O Gift. All Sinners take 10 damage.")
    assert mixed["gains"] and mixed["negative"]
    assert not parse_desc("Gain 2 Damage Up next turn")["negative"]


def test_dialog_with_next_arrow_and_dim_skip_clicks_the_arrow():
    # live 12/05 戰中異想體事件：按過 SKIP 後 SKIP 變暗、對話框右下出現 ▼，舊版認不出場景 → 20 秒 scene_timeout
    from limbus_auto.config.schema import Settings
    from limbus_auto.domain.actions import ActionKind
    from limbus_auto.workflows.event import EventWorkflow
    from tests.live_helpers import live_view

    view = live_view("event_dialog_next_01.png")
    assert view.scene == "event" and not view.has("event.skip")
    step = EventWorkflow(Settings()).step(view)
    assert step.kind is ActionKind.CLICK and step.reason == "event:dialog_next_click"
    assert abs(step.point[0] - 922) < 10 and abs(step.point[1] - 757) < 10
