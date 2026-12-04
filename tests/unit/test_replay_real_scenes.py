"""真實場景辨識＋DirectoryCapture 回放：用 AALC 錨點圖排出 lobby→…→battle→defeat 序列。"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from limbus_auto.config.schema import Settings
from limbus_auto.diagnostics.replay import DirectoryCapture
from limbus_auto.domain.states import TerminationReason as T
from limbus_auto.imaging.imageio import read_image, write_image
from limbus_auto.perception.factory import TEMPLATES_DIR, build_recognizer
from limbus_auto.perception.sensor import SceneSensor
from limbus_auto.workflows.mirror import MirrorWorkflow
from tests.run_helpers import Rig, keys, with_team_highlight

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "screens" / "aalc"


@pytest.fixture(scope="module")
def sensor():
    return SceneSensor(build_recognizer("en", with_ocr=False))


def screen(*names: str, card: bool = False) -> np.ndarray:
    img = np.maximum.reduce([read_image(FIX / f"{n}.png") for n in names])
    if card:
        tmpl = read_image(TEMPLATES_DIR / "shared" / "battle" / "win_rate_card.png")
        h, w = tmpl.shape[:2]
        img = img.copy()
        img[300:300 + h, 100:100 + w] = tmpl
    return img


def write_sequence(tmp_path: Path, frames: list[np.ndarray]) -> DirectoryCapture:
    d = tmp_path / "seq"
    d.mkdir()
    for i, f in enumerate(frames):
        write_image(d / f"{i:03d}.png", f)
    return DirectoryCapture(d)


LOBBY = screen("shared__lobby__drive")
MD_TAB = screen("en__md_entry__mirror_dungeons")
MD_ENTER = screen("en__md_entry__enter")
MD_CONFIRM = screen("shared__md_entry__enter_mirror")
TEAM = screen("en__team__select_confirm")
GIFT = screen("en__init_gift__charge", "en__init_gift__confirm")
SELECT = screen("shared__battle__win_rate", "shared__battle__turn")
SELECT_CARD = screen("shared__battle__win_rate", "shared__battle__turn", card=True)
ACTIVE = screen("shared__battle__pause")
# 戰敗＝鍊條＋✓ Confirm 同時命中（live 12/04 後收緊；AALC 只有 ✓ 的黑幕圖已不算戰敗）→ 用實機戰敗彈窗
DEFEAT = cv2.resize(read_image(FIX.parent / "live" / "defeat_popup_01.png"), (1920, 1080), interpolation=cv2.INTER_AREA)
RESULT = screen("shared__battle__finish_confirm")


def test_fixture_scenes_are_what_the_sequences_assume(sensor):
    from limbus_auto.imaging.context import FrameContext
    from limbus_auto.imaging.frame_source import frame_from_image

    expect = {"lobby": LOBBY, "md_entry": MD_TAB, "team_select": TEAM, "init_gift": GIFT,
              "battle_select": SELECT, "battle_active": ACTIVE, "defeat": DEFEAT, "battle_result": RESULT}
    for scene, img in expect.items():
        assert sensor.observe(FrameContext(frame_from_image(img))).scene == scene


def team(slot: int) -> np.ndarray:
    """選隊頁＋第 slot 格的橘色選取框（AALC 圖的清單位置與實機不同，選取狀態用畫的）。"""
    import cv2

    return with_team_highlight(cv2.resize(TEAM, (1920, 1080)), slot)


def test_lobby_to_first_battle_end_with_real_recognizer(tmp_path, sensor):
    frames = [LOBBY, MD_TAB, MD_ENTER, MD_CONFIRM, team(1), team(2), GIFT, GIFT, GIFT, SELECT, SELECT_CARD,
              ACTIVE, ACTIVE, RESULT]
    rig = Rig(tmp_path, write_sequence(tmp_path, frames), sensor)
    res = rig.run(MirrorWorkflow(Settings(team_slot=2)))
    assert res.reason is T.COMPLETED, res
    assert [c[0] for c in rig.sent] == ["click"] * 9 + ["key", "key"]
    x, y = rig.sent[0][1]
    assert 1386 <= x <= 1559 and 879 <= y <= 1018  # 點在 lobby.drive 範圍內
    assert keys(rig) == ["p", "enter"]


def test_lobby_to_defeat_sends_nothing_after_defeat(tmp_path, sensor):
    frames = [SELECT, SELECT_CARD, ACTIVE, DEFEAT, MD_TAB]
    rig = Rig(tmp_path, write_sequence(tmp_path, frames), sensor)
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.DEFEAT
    assert [c[0] for c in rig.sent] == ["key", "key"]
    assert rig.capture._i == 4  # 戰敗幀之後不再取幀


def test_p_without_card_evidence_never_reaches_enter(tmp_path, sensor):
    frames = [SELECT] * 12
    rig = Rig(tmp_path, write_sequence(tmp_path, frames), sensor)
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.UNKNOWN and keys(rig) == ["p", "p"]


def test_black_screens_then_script_end_stop_unknown(tmp_path, sensor):
    frames = [np.zeros((1080, 1920, 3), np.uint8)] * 3
    rig = Rig(tmp_path, write_sequence(tmp_path, frames), sensor)
    res = rig.run(MirrorWorkflow())
    assert res.reason is T.UNKNOWN and rig.sent == []
