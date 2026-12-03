from limbus_auto.domain.steps import Act, Stop, Wait
from limbus_auto.imaging.ocr import OcrLine
from limbus_auto.perception.shop import (COST_ROI, SHELF_ROI, ShelfItem, match_gift_name, parse_shelf)
from limbus_auto.workflows.shop import ShopWorkflow, plan_purchases
from tests.live_helpers import live_view_ocr

W = {"charge": 3, "tremor": 2, "bleed": 1, "other": 0}

# live 2026-12-02 商店貨架的 OCR 輸出（1920 基準）
SHELF_LINES = [
    ("??", (933, 465, 25, 25)), ("194", (1159, 464, 35, 27)), ("208", (1388, 465, 38, 25)), ("150", (1620, 464, 34, 27)),
    ("ReplaceSinclair'sSkill", (841, 501, 193, 22)), ("GatheringSkulls", (1091, 502, 153, 20)),
    ("DecamillennialStewpot", (1302, 502, 192, 20)), ("MeltedParaffin", (1556, 505, 144, 17)),
    ("148", (916, 694, 48, 27)), ("High-tensility Shoes", (840, 730, 194, 25)),
]


def lines(raw):
    return [OcrLine(t, b, 0.95) for t, b in raw]


def test_match_gift_name_finds_catalog_gift_despite_missing_spaces():
    assert match_gift_name("GatheringSkulls", 194)[0] == "gathering_skulls"


def test_match_gift_name_accepts_exact_three_letter_names_only():
    assert match_gift_name("Awe", 207)[0] == "awe"  # live run 2 貨架：流血飾品被略過
    assert match_gift_name("Aw3", 207)[0] is None


def test_match_gift_name_returns_none_for_non_gift_text():
    assert match_gift_name("ReplaceSinclair'sSkill", None)[0] is None


def test_parse_shelf_pairs_names_with_prices_above_them():
    items = parse_shelf(lines(SHELF_LINES))
    by_id = {i.gift_id: i for i in items}
    assert by_id["gathering_skulls"].price == 194
    assert by_id["high_tensility_shoes"].price == 148
    assert abs(by_id["gathering_skulls"].click[0] - 1167) < 5 and abs(by_id["gathering_skulls"].click[1] - 396) < 8


def test_parse_shelf_marks_purchased_item():
    raw = SHELF_LINES + [("Purchased", (905, 560, 60, 18))]
    shoes = [i for i in parse_shelf(lines(raw)) if i.gift_id == "high_tensility_shoes"][0]
    assert shoes.purchased


def item(gid, price, purchased=False, x=0):
    return ShelfItem(gid, gid, price, (x, 0), purchased)


def test_plan_buys_only_positive_score_and_affordable_highest_first():
    items = [item("gathering_skulls", 194), item("a", 10)]  # pierce 無權重 → 0 分
    plan, skipped = plan_purchases(items, 500, W)
    assert plan == [] and any("score=" in s for s in skipped)


def test_plan_prefers_charge_over_bleed_and_respects_budget():
    import limbus_auto.workflows.shop as shop

    scores = {"c": 3, "b": 1}
    orig = shop.gift_score
    shop.gift_score = lambda gid, w: scores.get(gid, 0)
    try:
        plan, skipped = plan_purchases([item("b", 100, x=0), item("c", 450, x=1)], 500, W)
        assert [d.item.gift_id for d in plan] == ["c"]
        assert any("too_expensive" in s for s in skipped)
    finally:
        shop.gift_score = orig


def test_plan_skips_purchased_and_unreadable_price():
    plan, skipped = plan_purchases([item("c", 10, purchased=True), ShelfItem("x", "c", None, (0, 0))], 500, W)
    assert plan == [] and len(skipped) == 2


def shop_view(name="shop_purchase_popup_01.png", cost="510"):
    return live_view_ocr(name, {tuple(COST_ROI): [(cost, (859, 176, 66, 57))],
                                tuple(SHELF_ROI): SHELF_LINES})


def test_shop_workflow_leaves_when_nothing_worth_buying_and_no_heal_money():
    wf = ShopWorkflow()
    view = live_view_ocr("shop_purchase_popup_01.png", {tuple(COST_ROI): [("50", (859, 176, 66, 57))],
                                                        tuple(SHELF_ROI): SHELF_LINES})
    assert view.has("shop.purchase")  # 購買確認框已開
    assert isinstance(wf.step(view), Stop)  # 沒有待購項目卻出現購買框 = 不該發生，不亂按


def test_shop_confirm_leave_clicks_only_the_confirm_button():
    wf = ShopWorkflow()
    view = live_view_ocr("shop_leave_confirm_01.png", {})
    assert isinstance(wf.confirm_leave(view), Wait)  # 第一幀只記位置（滑入動畫）
    step = wf.confirm_leave(view)
    assert isinstance(step, Act) and abs(step.point[0] - 1088) < 6 and abs(step.point[1] - 739) < 8


def test_parse_shelf_prefers_catalog_price_when_ocr_drops_a_digit():
    raw = [("14", (1160, 464, 20, 27)), ("Green Spirit", (1091, 502, 153, 20))]
    item = parse_shelf(lines(raw))[0]
    assert item.gift_id == "green_spirit" and item.price == 146


def test_plan_excludes_already_bought_gift_even_without_purchased_label():
    items = [ShelfItem("Green Spirit", "green_spirit", 146, (0, 0))]
    plan, skipped = plan_purchases(items, 900, {"tremor": 2, "other": 0}, frozenset({"green_spirit"}))
    assert plan == [] and skipped == ["Green Spirit:purchased"]


def test_plan_buys_tremor_gift_with_default_weights():
    items = [ShelfItem("Green Spirit", "green_spirit", 146, (0, 0)), ShelfItem("Meat", "meat_tenderizer", 155, (1, 0))]
    plan, _ = plan_purchases(items, 900, W)
    assert [d.item.gift_id for d in plan] == ["green_spirit"]


def test_confirm_leave_waits_while_confirm_button_has_not_appeared_then_stops():
    wf = ShopWorkflow()
    view = live_view_ocr("map_01.png", {})  # 沒有 mirror_menu.confirm 證據
    steps = [wf.confirm_leave(view) for _ in range(20)]
    assert isinstance(steps[0], Wait) and isinstance(steps[-1], Stop)


def test_item_click_without_popup_is_retried_once_then_skipped():
    # live run 3：買完一件後點下一件只亮框沒跳購買框 → 舊流程 postcondition_failed 停下
    from limbus_auto.workflows.shop import BuyDecision

    wf = ShopWorkflow()
    view = live_view_ocr("shop_item_selected_no_popup_01.png", {})
    assert view.scene == "shop" and not view.has("shop.purchase")
    d = BuyDecision(ShelfItem("Wound Clerid", "wound_clerid", 202, (1627.0, 399.5)), 1, "score=1")
    wf._plan, wf._pending = [], d
    retry = wf.step(view)
    assert isinstance(retry, Act) and retry.point == (1627.0, 399.5) and retry.reason.endswith("retry")
    assert retry.retryable
    after = wf.step(view)  # 再失敗：放棄這件，改走離開
    assert isinstance(after, Act) and after.reason == "shop:leave"
    assert any("never opened" in n for n in wf.notes)


def test_plan_buys_other_gifts_after_keyword_ones_but_never_skill_replacements():
    items = [ShelfItem("Replace Yi Sang's Skill", None, 77, (0, 0)), item("meat_tenderizer", 155, x=1),
             ShelfItem("Green Spirit", "green_spirit", 146, (2, 0))]
    plan, skipped = plan_purchases(items, 400, W, buy_other=True)
    assert [d.item.gift_id for d in plan] == ["green_spirit", "meat_tenderizer"]  # 關鍵字優先，其他其次
    assert any("not_a_known_gift" in s for s in skipped)


def shelf_state(wf, cost, rerollable=2):
    wf._plan, wf._cost, wf._rerollable = [], cost, rerollable


def test_shop_refreshes_up_to_the_limit_then_leaves_without_healing():
    from limbus_auto.config.schema import Settings

    wf = ShopWorkflow(Settings(shop_refresh_max=3, shop_keyword_refresh_min_cost=5000))
    view = live_view_ocr("shop_item_selected_no_popup_01.png", {})
    reasons = []
    for _ in range(4):
        shelf_state(wf, 1000)
        step = wf.step(view)
        if isinstance(step, Wait):  # 刷新後的翻牌等待；之後的貨架仍沒有想買的
            shelf_state(wf, 1000)
            step = wf.step(view)
        reasons.append(step.reason)
    assert [r.split(" ")[0] for r in reasons] == ["shop:refresh"] * 3 + ["shop:leave"]


def test_shop_does_not_refresh_when_money_cannot_buy_anything_after():
    wf = ShopWorkflow()
    shelf_state(wf, 100)
    step = wf.step(live_view_ocr("shop_item_selected_no_popup_01.png", {}))
    assert step.reason == "shop:leave"


def test_rich_shop_uses_one_keyword_refresh_on_the_top_weighted_keyword():
    from limbus_auto.workflows.shop import KEYWORD_DIALOG_REFRESH, KEYWORD_POINTS, refresh_keyword

    assert refresh_keyword(W) == "charge"
    wf = ShopWorkflow()
    shelf_state(wf, 1627)
    open_kw = wf.step(live_view_ocr("shop_item_selected_no_popup_01.png", {}))
    assert open_kw.reason.startswith("shop:open_keyword_refresh")
    dialog = live_view_ocr("shop_keyword_refresh_01.png", {})
    assert dialog.has("shop.keyword_refresh_title")
    select = wf.step(dialog)
    assert select.point == KEYWORD_POINTS["charge"]
    confirm = wf.step(dialog)
    assert confirm.point == KEYWORD_DIALOG_REFRESH and confirm.reason.startswith("shop:keyword_refresh charge")
    shelf_state(wf, 1537)
    view = live_view_ocr("shop_item_selected_no_popup_01.png", {})
    assert isinstance(wf.step(view), Wait)  # 翻牌等待
    shelf_state(wf, 1537)
    assert wf.step(view).reason.startswith("shop:refresh 1/3")  # 只用一次 Keyword Refresh，之後是一般刷新


def test_keyword_dialog_we_did_not_open_is_cancelled():
    from limbus_auto.workflows.shop import KEYWORD_DIALOG_CANCEL

    step = ShopWorkflow().step(live_view_ocr("shop_keyword_refresh_01.png", {}))
    assert step.point == KEYWORD_DIALOG_CANCEL


def test_no_refresh_when_every_gift_slot_is_already_bought():
    # live run 4：四格都買了，刷新只換掉「Replace 技能」格，3 次刷新＋Keyword Refresh 白花 225 Cost
    wf = ShopWorkflow()
    shelf_state(wf, 1048, rerollable=0)
    assert wf.step(live_view_ocr("shop_item_selected_no_popup_01.png", {})).reason == "shop:leave"


def test_other_gifts_are_planned_only_after_refreshing_is_done():
    # 這個貨架全是 0 分飾品：刷新階段不買（留給刷新換掉），進入「其他飾品」階段才買
    wf = ShopWorkflow()
    view = live_view_ocr("shop_item_selected_no_popup_01.png",
                         {tuple(COST_ROI): [("1048", (859, 176, 66, 57))], tuple(SHELF_ROI): SHELF_LINES})
    wf._survey(view)
    assert wf._plan == [] and wf._rerollable == 4
    wf._others_phase = True
    wf._survey(view)
    assert [d.item.gift_id for d in wf._plan] == ["gathering_skulls"]  # 同分取最左


class _RestOptions:
    """治療選項頁（沒有 live 截圖）：只有 rest.return。"""
    scene = "rest"

    def has(self, tid):
        return tid == "rest.return"

    def anchor_center(self, tid):
        return (1700.0, 950.0) if tid == "rest.return" else None


def test_rest_page_without_heal_setting_only_returns():
    # Codex 審查：開啟時已在治療頁、或接管後停在那裡，不能因 shop_heal=False 以外的路徑點全體治療
    step = ShopWorkflow().step(_RestOptions())
    assert isinstance(step, Act) and step.reason == "shop:heal_return"


def _popup(title, name):
    from limbus_auto.workflows.shop import POPUP_NAME_ROI, POPUP_TITLE_ROI

    canned = {tuple(COST_ROI): [("510", (859, 176, 66, 57))], tuple(SHELF_ROI): SHELF_LINES}
    if title:
        canned[tuple(POPUP_TITLE_ROI)] = [(title, (680, 235, 300, 30))]
    if name:
        canned[tuple(POPUP_NAME_ROI)] = [(n, (540, 570 + 30 * i, 200, 28)) for i, n in enumerate(name)]
    return live_view_ocr("shop_purchase_popup_01.png", canned)


def _pending_wf(name_text, gift_id):
    from limbus_auto.workflows.shop import BuyDecision

    wf = ShopWorkflow()
    wf._pending = BuyDecision(ShelfItem(name_text, gift_id, 148, (1200.0, 500.0)), 3, "test")
    return wf


def test_purchase_confirmed_only_when_popup_shows_the_planned_gift():
    # Codex 審查 #5：按 Purchase 前核對確認框的標題與商品名
    ok = _pending_wf("High-tensility Shoes", None).step(_popup("Purchase E.G.0 Gifts", ["High-tensility", "Shoes"]))
    assert isinstance(ok, Act) and ok.reason.startswith("shop:purchase")
    wrong = _pending_wf("Melted Paraffin", None).step(_popup("Purchase E.G.0 Gifts", ["High-tensility", "Shoes"]))
    assert isinstance(wrong, Stop) and "item_mismatch" in wrong.detail
    skill = _pending_wf("High-tensility Shoes", None).step(_popup("Replace Skill", ["High-tensility", "Shoes"]))
    assert isinstance(skill, Stop) and "not_a_gift" in skill.detail


def test_unreadable_purchase_popup_waits_then_stops():
    from limbus_auto.workflows.shop import MAX_POPUP_READS

    wf = _pending_wf("High-tensility Shoes", None)
    view = _popup(None, None)
    steps = [wf.step(view) for _ in range(MAX_POPUP_READS)]
    assert all(isinstance(s, Wait) for s in steps[:-1]) and isinstance(steps[-1], Stop)


def test_resume_drops_shelf_plan_but_keeps_irreversible_progress():
    # Codex #10：接管期間貨架可能被刷新／重排，恢復後要重新辨識；已買與刷新次數不能重置
    from limbus_auto.workflows.shop import BuyDecision

    wf = ShopWorkflow()
    d = BuyDecision(ShelfItem("Green Spirit", "green_spirit", 146, (1100.0, 400.0)), 2, "score=2")
    wf._plan, wf._pending, wf._leave_pt = [d], d, (1.0, 2.0)
    wf._bought, wf._refreshes, wf._kw_opened = {"meat_tenderizer"}, 2, True
    wf.on_resume()
    assert wf._plan is None and wf._pending is None and wf._leave_pt is None
    assert wf._bought == {"meat_tenderizer"} and wf._refreshes == 2 and wf._kw_opened
