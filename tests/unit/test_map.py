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


def test_map_workflow_clicks_the_battle_node_not_the_unimplemented_event():
    wf, view = MapWorkflow(Settings()), live_view("map_01.png")
    wf.step(view)  # 第一幀只記位置
    step = wf.step(view)
    assert isinstance(step, Act) and step.kind is ActionKind.CLICK
    assert abs(step.point[0] - 1087) < 5 and abs(step.point[1] - 743) < 5


def test_choose_returns_none_when_only_unimplemented_kinds():
    assert choose([MapNode("event", (1, 1), 1.0), MapNode("shop", (1, 2), 1.0)]) is None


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
