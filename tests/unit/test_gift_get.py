from limbus_auto.domain.steps import Act, Wait
from limbus_auto.workflows.gift_get import COUNT_ROI, TITLE_ROI, GiftGetWorkflow, parse_count
from limbus_auto.workflows.gift_pick import pick_by_names
from tests.live_helpers import live_view_ocr

W = {"charge": 3, "tremor": 2, "bleed": 1, "other": 0}
TITLES = [("Dust to Dust", (488, 276, 147, 23)), ("Fluorescent Lamp", (852, 270, 209, 30)),
          ("Curriculum Vitae", (1256, 275, 197, 24))]


def test_parse_count_reads_select_progress():
    assert parse_count("Select 0/1") == (0, 1) and parse_count("1 / 2") == (1, 2) and parse_count("") == (0, 1)


def test_pick_by_names_prefers_charge_gift():
    best = pick_by_names([t for t, _ in TITLES], W)[0]
    assert best.index == 2 and best.score == 3


def test_pick_by_names_falls_back_to_leftmost_when_nothing_recognised():
    best = pick_by_names(["zzzz qqqq", "xxxx wwww"], W)[0]
    assert best.index == 0 and best.reason.startswith("fallback")


def test_workflow_clicks_the_charge_card_first():
    wf = GiftGetWorkflow()
    view = live_view_ocr("gift_pick_01.png", {tuple(TITLE_ROI): TITLES, tuple(COUNT_ROI): [("0/1", (1742, 840, 62, 55))]})
    assert isinstance(wf.step(view), Wait)  # ≤ƒ§@¶∏•u∞O§Uº–√D°]µ•∞ µe√≠©w°^
    step = wf.step(view)
    assert isinstance(step, Act) and abs(step.point[0] - 1354) < 10


def test_single_preselected_card_goes_straight_to_select():
    wf = GiftGetWorkflow()
    ocr = {tuple(TITLE_ROI): [("Tomorrow's Fortune", (830, 270, 260, 30))]}
    view = live_view_ocr("gift_pick_single_selected_01.png", ocr)
    wf.step(view)  # º–√D≤ƒ§@¶∏•u∞Oø˝
    step = wf.step(view)
    assert isinstance(step, Act) and "select" in step.reason


def test_disabled_select_button_is_not_clicked_before_picking_a_card():
    from limbus_auto.workflows.gift_get import select_enabled

    assert not select_enabled(live_view_ocr("gift_pick_01.png", {}))
    assert select_enabled(live_view_ocr("gift_pick_single_selected_01.png", {}))


def test_get_popup_over_pick_screen_clicks_confirm_not_select():
    step = GiftGetWorkflow().step(live_view_ocr("gift_get_over_pick_01.png", {}))
    assert isinstance(step, Act) and "confirm" in step.reason


def test_card_click_is_retried_when_counter_still_shows_unselected_then_gives_up():
    wf = GiftGetWorkflow()
    view = live_view_ocr("gift_pick_01.png", {tuple(TITLE_ROI): TITLES, tuple(COUNT_ROI): [("0/1", (1742, 840, 62, 55))]})
    wf.step(view)  # Ê®ôÈ°åÁ¨¨‰∏ÄÊ¨°Âè™Ë®òÈåÑ
    steps = [wf.step(view) for _ in range(5)]
    clicks = [s for s in steps if isinstance(s, Act)]
    assert len(clicks) == 3 and all(abs(c.point[0] - 1354) < 10 for c in clicks)
    from limbus_auto.domain.steps import Stop
    assert isinstance(steps[3], Stop) and "count_stuck" in steps[3].detail


def test_owned_gift_is_skipped_for_the_next_best():
    # ‰ΩøÁî®ËÄÖ 2026-12-02ÔºöBoss ÂæåÁöÑÈ£æÂìÅÂèØËÉΩÊòØÂ∑≤Á∂ìÊúâÁöÑÔºàÂç°ÁâáÂ∑¶‰∏äËßí„ÄåOwned„ÄçÔºâÔºåË¶ÅÊîπÈÅ∏Âà•ÁöÑ
    best = pick_by_names([t for t, _ in TITLES], W, owned=frozenset({2}))[0]
    assert best.index != 2


def test_workflow_reads_owned_marker_and_avoids_that_card():
    from limbus_auto.workflows.gift_get import OWNED_ROI

    wf = GiftGetWorkflow()
    ocr = {tuple(TITLE_ROI): TITLES, tuple(COUNT_ROI): [("0/1", (1742, 840, 62, 55))],
           tuple(OWNED_ROI): [("Owned", (1190, 228, 60, 20)), ("Acquire E.G.O Gift", (1373, 237, 150, 18))]}
    view = live_view_ocr("gift_pick_01.png", ocr)
    assert isinstance(wf.step(view), Wait)
    step = wf.step(view)
    assert isinstance(step, Act) and abs(step.point[0] - 1354) > 100  # ‰∏çÈªû Curriculum VitaeÔºàÂ∑≤ÊìÅÊúâÔºâ
    assert any("owned" in n for n in wf.notes)
