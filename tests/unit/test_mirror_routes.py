"""MirrorWorkflow 對 M5b 場景的路由（live fixture，不送輸入）。"""
from limbus_auto.config.schema import Settings
from limbus_auto.domain.steps import Act, Wait
from limbus_auto.workflows.mirror import MirrorWorkflow
from tests.live_helpers import live_view


def test_gift_get_popup_over_reward_card_clicks_confirm_not_card():
    step = MirrorWorkflow(Settings(), until="run_end").step(live_view("reward_gift_get_01.png"))
    assert isinstance(step, Act) and step.reason == "gift_get:confirm"


def test_gift_get_popup_over_shop_clicks_confirm():
    step = MirrorWorkflow(Settings(), until="run_end").step(live_view("shop_gift_get_01.png"))
    assert isinstance(step, Act) and step.reason == "gift_get:confirm"


def test_leave_shop_dialog_recognised_as_popup_is_handled_by_shop_not_stop():
    wf = MirrorWorkflow(Settings(), until="run_end")
    view = live_view("shop_leave_confirm_02.png")
    assert view.scene == "popup"
    assert isinstance(wf.step(view), Wait)  # 滑入中：先等位置穩定，不會當成 unhandled_popup


def test_leave_shop_dialog_confirm_is_clicked_once_position_is_stable():
    wf = MirrorWorkflow(Settings(), until="run_end")
    view = live_view("shop_leave_confirm_01.png")
    wf.step(view)
    step = wf.step(view)
    assert isinstance(step, Act) and step.reason == "shop:leave_confirm"


def test_boss_ahead_on_map_is_selected_as_last_resort():
    wf = MirrorWorkflow(Settings(), until="run_end")
    view = live_view("map_05.png")
    wf.step(view)
    step = wf.step(view)
    assert isinstance(step, Act) and "boss" in step.reason


def test_shop_node_in_red_floor_is_selected():
    wf = MirrorWorkflow(Settings(), until="run_end")
    view = live_view("map_08.png")
    wf.step(view)
    step = wf.step(view)
    assert isinstance(step, Act) and "shop" in step.reason

