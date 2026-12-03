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
