from limbus_auto.config.schema import Settings
from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.steps import Wait
from limbus_auto.workflows.theme_pack import TITLE_ROI, ThemePackWorkflow, group_titles, match_theme
from tests.live_helpers import live_view_ocr


class L:
    def __init__(self, text, box):
        self.text, self.box = text, box


# live run 6 Floor 1 主題包（5 張重疊卡）的 OCR
RUN6_F1 = [("Nest,Workshop,and", (1127, 649, 227, 46)), ("Nagel und Hammer", (206, 669, 238, 31)),
           ("The Outcast", (532, 667, 178, 38)), ("The Forgotten", (823, 668, 210, 49)),
           ("Faith & Erosion", (1457, 664, 221, 42)), ("Technology", (1175, 675, 128, 40))]


def test_multi_line_titles_are_joined_per_card():
    titles = [t for t, _ in group_titles([L(*x) for x in RUN6_F1])]
    assert titles == ["Nagel und Hammer", "The Outcast", "The Forgotten", "Nest,Workshop,and Technology", "Faith & Erosion"]


def test_ocr_titles_match_catalog_themes():
    assert match_theme("Nest,Workshop,and Technology")["name"].startswith("Nest, Workshop")
    assert match_theme("Automated Facto")["name"] == "Automated Factory"
    assert match_theme("FA") is None


def drag_for(lines, settings):
    view = live_view_ocr("theme_pack_01.png", {tuple(TITLE_ROI): lines})
    wf = ThemePackWorkflow(settings)
    assert isinstance(wf.step(view), Wait)  # 第一次只記卡名，連續兩次相同才決定
    return wf.step(view)


def test_blacklisted_automated_factory_is_never_dragged():
    # live run 6 Floor 2：舊流程固定拖 x=640，5 張卡時剛好是 Automated Factory（使用者：以後都跳掉）
    lines = [("Automated Factory", (560, 670, 200, 30)), ("To be Cleaved", (993, 660, 207, 40))]
    act = drag_for(lines, Settings(theme_blacklist=["Automated Factory"]))
    assert act.kind is ActionKind.DRAG and abs(act.point[0] - 1096.5) < 1
    assert "Automated Factory" in act.reason and "skipped" in act.reason


def test_higher_keyword_score_pack_wins_over_leftmost():
    act = drag_for(RUN6_F1, Settings())
    assert act.kind is ActionKind.DRAG and act.reason.startswith("theme_pack:drag score=")


def test_waits_while_cards_fade_in_instead_of_dragging_blind():
    # live run 13：Floor 1 畫面全黑時讀不到卡名，舊流程直接拖最左 → Automated Factory
    from limbus_auto.workflows.theme_pack import MAX_NAME_WAITS

    wf = ThemePackWorkflow(Settings(theme_blacklist=["Automated Factory"]))
    dark = live_view_ocr("theme_pack_01.png", {tuple(TITLE_ROI): []})
    assert all(isinstance(wf.step(dark), Wait) for _ in range(MAX_NAME_WAITS))
    lines = [("Automated Factory", (560, 670, 200, 30)), ("To be Cleaved", (993, 660, 207, 40))]
    lit = live_view_ocr("theme_pack_01.png", {tuple(TITLE_ROI): lines})
    wf = ThemePackWorkflow(Settings(theme_blacklist=["Automated Factory"]))
    wf.step(dark)
    wf.step(lit)
    act = wf.step(lit)
    assert act.kind is ActionKind.DRAG and "To be Cleaved" in act.reason


def test_unreadable_titles_with_blacklist_stop_instead_of_dragging_blind():
    # Codex 審查：讀不到卡名時盲拖最左卡可能正是黑名單（Automated Factory）
    from limbus_auto.domain.steps import Stop
    from limbus_auto.workflows.theme_pack import MAX_NAME_WAITS

    wf = ThemePackWorkflow(Settings(theme_blacklist=["Automated Factory"]))
    dark = live_view_ocr("theme_pack_01.png", {tuple(TITLE_ROI): []})
    for _ in range(MAX_NAME_WAITS):
        wf.step(dark)
    step = wf.step(dark)
    assert isinstance(step, Stop) and "titles_unreadable" in step.detail


# ---------------- 全是黑名單：Refresh／最不危險（使用者 2026-12-04） ----------------
BAD = [("The Wedge in the Wake of Dawnbreak", (560, 670, 300, 30)), ("Hatred and Despair", (993, 660, 207, 40))]
GOOD = [("Faith & Erosion", (560, 670, 200, 30)), ("Vain Pride", (993, 660, 207, 40))]
BLACK = ["The Wedge in the Wake of Dawnbreak", "Vain Pride", "Hatred and Despair"]


def settle(wf, view):
    """連續兩次相同卡名才決定：回傳決定後的 step。"""
    step = wf.step(view)
    while isinstance(step, Wait):
        step = wf.step(view)
    return step


def test_all_blacklisted_presses_refresh_then_picks_allowed_pack():
    wf = ThemePackWorkflow(Settings(theme_blacklist=BLACK))
    bad = live_view_ocr("theme_pack_01.png", {tuple(TITLE_ROI): BAD})
    assert bad.has("theme_pack.refresh")
    step = settle(wf, bad)
    assert step.kind is ActionKind.CLICK and step.reason.startswith("theme_pack:refresh 1/3")
    assert step.point == bad.anchor_center("theme_pack.refresh") and not step.retryable
    good = live_view_ocr("theme_pack_01.png", {tuple(TITLE_ROI): GOOD})
    act = settle(wf, good)
    assert act.kind is ActionKind.DRAG and "Faith & Erosion" in act.reason and "Vain Pride" in act.reason
    assert wf.picks == ["Faith & Erosion"]


def test_refresh_without_effect_means_exhausted_then_least_dangerous():
    from limbus_auto.workflows.theme_pack import REFRESH_SETTLE_WAITS

    wf = ThemePackWorkflow(Settings(theme_blacklist=BLACK))
    bad = live_view_ocr("theme_pack_01.png", {tuple(TITLE_ROI): BAD})
    assert settle(wf, bad).kind is ActionKind.CLICK
    waits = 0
    step = wf.step(bad)
    while isinstance(step, Wait):
        waits += 1
        step = wf.step(bad)
    assert waits >= REFRESH_SETTLE_WAITS  # 換卡動畫的寬限
    # 卡名沒變＝次數用完：選黑名單排最後（最不危險）的 Hatred and Despair，不再按 Refresh
    assert step.kind is ActionKind.DRAG and "least_dangerous_blacklisted:Hatred and Despair" in step.reason


def test_refresh_limit_per_run_then_least_dangerous():
    wf = ThemePackWorkflow(Settings(theme_blacklist=BLACK, theme_refresh_max=1))
    bad = live_view_ocr("theme_pack_01.png", {tuple(TITLE_ROI): BAD})
    bad2 = live_view_ocr("theme_pack_01.png", {tuple(TITLE_ROI): list(reversed(BAD))})
    assert settle(wf, bad).kind is ActionKind.CLICK
    step = settle(wf, bad2)  # 換了卡但還是全黑名單，次數已用完
    assert step.kind is ActionKind.DRAG and "least_dangerous_blacklisted:Hatred and Despair" in step.reason


def test_default_blacklist_contains_user_avoid_list_in_danger_order():
    black = Settings().theme_blacklist
    assert black[0] == "The Wedge in the Wake of Dawnbreak"
    for name in ("Automated Factory", "Yield My Flesh to Claim Their Bones", "Crawling Abyss", "Vain Pride",
                 "Insignificant Envy", "Hatred and Despair", "Murder on the WARP Express", "The Dusk of Amber",
                 "Nocturnal Sweeping", "Spring Cultivation"):
        assert name in black and match_theme(name)["name"] == name


def test_unmatched_title_ranks_after_recognised_packs():
    # live 12/04 Floor 2：S.E.A. 花體卡名 OCR 成亂碼、對不到 catalog；同分時它在最左而被選上。
    # 認不出的卡可能正是黑名單包，所以排在認得的卡之後
    lines = [("Gaw7 S trange Seas Ahead! E Hondson S:E.A", (200, 670, 200, 30)),
             ("Lake World", (993, 660, 207, 40))]
    act = drag_for(lines, Settings())
    assert act.kind is ActionKind.DRAG and "Lake World" in act.reason
