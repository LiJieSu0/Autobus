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
    assert isinstance(wf.step(view), Wait)  # ²Ä¤@¦¸¥u°O¤U¼ÐÃD¡]µ¥°ÊµeÃ­©w¡^
    step = wf.step(view)
    assert isinstance(step, Act) and abs(step.point[0] - 1354) < 10


def test_single_preselected_card_goes_straight_to_select():
    wf = GiftGetWorkflow()
    ocr = {tuple(TITLE_ROI): [("Tomorrow's Fortune", (830, 270, 260, 30))]}
    view = live_view_ocr("gift_pick_single_selected_01.png", ocr)
    wf.step(view)  # ¼ÐÃD²Ä¤@¦¸¥u°O¿ý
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
    wf.step(view)  # æ¨™é¡Œç¬¬ä¸€æ¬¡åªè¨˜éŒ„
    steps = [wf.step(view) for _ in range(5)]
    clicks = [s for s in steps if isinstance(s, Act)]
    assert len(clicks) == 3 and all(abs(c.point[0] - 1354) < 10 for c in clicks)
    from limbus_auto.domain.steps import Stop
    assert isinstance(steps[3], Stop) and "count_stuck" in steps[3].detail
