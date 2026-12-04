from limbus_auto.config.schema import Settings
from limbus_auto.domain.actions import ActionKind
from limbus_auto.domain.steps import Act, Stop
from limbus_auto.perception.map import MapNode, next_nodes
from limbus_auto.workflows.map import MapWorkflow, choose
from tests.live_helpers import live_view


def test_next_nodes_finds_event_and_battle_in_next_column_with_train():
    train, nodes = next_nodes(live_view("map_01.png"))
    assert train is not None and abs(train[0] - 705) < 5
    assert [n.kind for n in nodes] == ["event", "battle"]
    assert abs(nodes[1].center[0] - 1087) < 5 and abs(nodes[1].center[1] - 743) < 5


def test_map_workflow_prefers_the_event_node_over_battle():
    wf, view = MapWorkflow(Settings()), live_view("map_01.png")
    wf.step(view)  # 第一幀只記位置
    step = wf.step(view)
    assert isinstance(step, Act) and step.kind is ActionKind.CLICK
    assert abs(step.point[0] - 1087) < 5 and abs(step.point[1] - 418) < 5  # 事件＝商店 > 普通戰鬥


def test_choose_returns_none_when_only_unimplemented_kinds():
    assert choose([MapNode("rest", (1, 1), 1.0), MapNode("mystery", (1, 2), 1.0)]) is None


def test_choose_prefers_shop_or_event_then_battle_then_elite_then_boss():
    kinds = ["boss", "elite", "battle", "shop"]
    nodes = [MapNode(k, (9, 100 + i), 1.0) for i, k in enumerate(kinds)]
    assert choose(nodes).kind == "shop"
    assert choose([n for n in nodes if n.kind != "shop"]).kind == "battle"
    assert choose([n for n in nodes if n.kind in ("boss", "elite")]).kind == "elite"


def test_unreachable_dark_node_in_same_column_is_ignored():
    train, nodes = next_nodes(live_view("map_06.png"))
    assert [n.kind for n in nodes] == ["battle"]  # 同欄的暗「?」節點沒有連到火車


def test_node_two_columns_away_is_not_a_next_step():
    train, nodes = next_nodes(live_view("map_09.png"))
    assert nodes == []  # 下下欄的亮戰鬥節點不能當下一步（下一欄的事件節點被 HUD 遮住 → 走拖曳流程）


def test_choose_prefers_topmost_among_battles():
    assert choose([MapNode("battle", (9, 500), 1), MapNode("battle", (9, 100), 1)]).center == (9, 100)


def test_map_workflow_stops_when_scene_is_not_map():
    step = MapWorkflow(Settings()).step(live_view("lobby_01.png"))
    assert isinstance(step, Stop)


def test_next_nodes_on_second_map_picks_battle_in_next_column_not_later_column():
    train, nodes = next_nodes(live_view("map_03.png"))
    battles = [n for n in nodes if n.kind == "battle"]
    assert len(battles) == 1 and abs(battles[0].center[0] - 1087) < 8 and abs(battles[0].center[1] - 424) < 8


def test_map_requires_two_consecutive_stable_frames_before_clicking():
    from limbus_auto.domain.steps import Wait
    wf = MapWorkflow(Settings())
    view = live_view("map_01.png")
    assert isinstance(wf.step(view), Wait)
    assert isinstance(wf.step(view), Act)


def test_map_pans_toward_center_when_next_node_is_hidden_then_gives_up():
    from limbus_auto.domain.steps import Wait
    wf, view = MapWorkflow(Settings()), live_view("map_04.png")
    steps = [wf.step(view) for _ in range(40)]
    drags = [s for s in steps if isinstance(s, Act) and s.kind is ActionKind.DRAG]
    assert 1 <= len(drags) <= 2 and drags[0].point2[1] > drags[0].point[1]  # 火車偏上 → 往下拖
    assert all(0 <= d.point2[1] < 1080 for d in drags)
    assert isinstance(steps[-1], Stop) and steps[-1].detail.startswith("not_implemented:")
    assert any(isinstance(s, Wait) for s in steps)


def test_red_floor_warning_elite_is_the_next_step():
    # live run 2 Floor 4：唯一的下一步是紅色 WARNING 精英節點，舊範本認不出 → not_implemented:unknown
    train, nodes = next_nodes(live_view("map_11_floor4_elite_red.png"))
    assert [n.kind for n in nodes] == ["elite"]
    assert abs(nodes[0].center[0] - 1089) < 5 and abs(nodes[0].center[1] - 770) < 5


def test_red_warning_elite_with_a_different_centre_icon_is_found():
    # live run 11 Floor 5：另一隻精英的中心圖示不同，舊門檻 0.8 認不出（0.73）
    train, nodes = next_nodes(live_view("map_12_floor5_elite_red.png"))
    assert [n.kind for n in nodes] == ["elite"]
    assert abs(nodes[0].center[0] - 1089) < 6


def test_dark_node_on_bright_orange_floor_is_not_reachable():
    # live run 13 Floor 3：背景是亮橘色，未連到的暗戰鬥節點外框亮度 ~70，舊門檻 70 誤判可走 → 點了沒反應卡住
    train, nodes = next_nodes(live_view("map_13_floor3_orange.png"))
    assert [n.kind for n in nodes] == ["elite"]


def test_theme_specific_battle_icons_are_found_on_the_grid():
    # live run 14 Floor 4（WARP Express）：戰鬥節點是主題包專屬怪物圖示，範本認不出 → 看棋盤格位置外框亮不亮
    train, nodes = next_nodes(live_view("map_14_floor4_warp.png"))
    assert [n.kind for n in nodes] == ["lit", "lit"]
    assert all(abs(n.center[0] - 1088) < 8 for n in nodes)
    assert abs(nodes[0].center[1] - 386) < 10 and abs(nodes[1].center[1] - 706) < 10


def _act(wf, view, limit=5):
    from limbus_auto.domain.steps import Wait

    for _ in range(limit):
        step = wf.step(view)
        if not isinstance(step, Wait):
            return step
    raise AssertionError("no act")


def test_node_that_does_not_move_the_train_is_skipped_next_time():
    # live 12/04 S.E.A.：下方暗的戰鬥節點旁有橘色「75」標記，被當成亮起而誤選；點了 3 次沒反應就停下。
    # 現在點一次沒反應（又回到火車同位置的地圖）就改點下一個候選（亮的精英節點）
    view = live_view("map_sea_badge_01.png")
    wf = MapWorkflow(Settings())
    first = _act(wf, view)
    assert isinstance(first, Act) and first.point == (1087.0, 743.0)
    second = _act(wf, view)
    assert isinstance(second, Act) and second.point == (1087.0, 421.0) and "elite" in second.reason


def test_purple_floor_event_node_is_found_when_template_center_is_off_hex_center():
    # live 12/04 Dregs of the Manor（紫色樓層）：唯一可走的是 "?" 事件節點，舊判定在範本中心量外框不夠亮 → not_implemented
    train, nodes = next_nodes(live_view("map_purple_event_01.png"))
    assert train is not None
    assert [n.kind for n in nodes] == ["event"] and abs(nodes[0].center[0] - 1088) < 5 and nodes[0].center[1] > 400
