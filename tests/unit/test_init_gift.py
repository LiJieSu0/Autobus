from limbus_auto.workflows.init_gift import SELECT_COUNT_ROI, InitGiftWorkflow
from tests.live_helpers import live_view_ocr

FIX = "init_gift_select_1of2_01.png"


def view_with_count(text):
    return live_view_ocr(FIX, {tuple(SELECT_COUNT_ROI): [(text, (1682, 851, 66, 55))]})


def picked_group_workflow():
    wf = InitGiftWorkflow()
    wf._group = "charge"
    return wf


def test_second_gift_is_picked_while_count_says_1_of_2():
    # live run 5：Star-shower 讓開局可選 2 個，舊流程選 1 個就按 Select → 遊戲跳「尚未選完」
    step = picked_group_workflow().step(view_with_count("1/2"))
    assert step.reason == "init_gift:gift_row_2 (1/2)"
    assert abs(step.point[1] - (880.5 - 330)) < 3


def test_confirm_only_when_count_is_full():
    step = picked_group_workflow().step(view_with_count("2/2"))
    assert step.reason == "init_gift:confirm (2/2)"


def test_without_readable_count_falls_back_to_one_gift():
    wf = picked_group_workflow()
    view = live_view_ocr(FIX, {})
    assert wf.step(view).reason == "init_gift:gift_row_1"
    assert wf.step(view).reason == "init_gift:confirm"


def test_rows_exhausted_but_count_short_stops_instead_of_confirming():
    # Codex 審查 #14：點擊被動畫吃掉時，三列都點過仍 1/2 → 不能按確認
    from limbus_auto.domain.steps import Stop

    wf = picked_group_workflow()
    wf._picked = 3
    step = wf.step(view_with_count("1/2"))
    assert isinstance(step, Stop) and step.detail == "init_gift_count_short:1/2"
