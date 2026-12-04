"""地圖感知：目前位置（火車）與下一欄可走節點的類型／位置（base 1920x1080 座標）。

節點類型以範本辨識；沒有範本的類型（精英／商店／休息／Boss 等）暫時看不見，由呼叫端在「沒有可選節點」時停止。
下一欄 = 火車右側、最靠近火車那一欄（x 在最小 cx ±COLUMN_TOL 內）。"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from limbus_auto.perception.view import View

# (節點類型, 範本 id, 門檻)。battle_lit 的亮起（可走）分數遠高於暗色（未到達）節點。
NODE_TEMPLATES = (
    ("battle", "map.node_battle_lit", 0.7),
    ("event", "map.node_event", 0.85),
    ("shop", "map.node_shop", 0.85),
    ("shop", "map.node_shop_red", 0.8),  # 紅色主題樓層（Floor 2）的實機裁切；藍色樓層範本在紅底只有 0.62
    ("boss", "map.node_boss", 0.8),  # 實機裁切（M5b）
    ("boss", "map.node_boss_red", 0.8),
    ("elite", "map.node_focused", 0.85),
    ("elite", "map.node_risky", 0.85),
    ("elite", "map.node_risky_red", 0.68),  # 紅色樓層 WARNING 環（Floor 4 實機）；中心怪物圖示不同時約 0.73，非精英最高 0.61
)
MIN_DX = 150  # 火車中心右側至少這麼遠才算「下一步」
MAX_DY = 450
MAX_DX = 520  # 欄距約 382；超過視為更後面的欄（Floor 3 實機：下下欄的亮節點被誤選）
COLUMN_TOL = 120
# 可達節點的六角外框會亮（青／紅發光），不可達的是暗灰：外框環（半徑 48~70）亮度 90 百分位，
# live 實測（半徑 36~70）可達 101~217、不可達 27（2026-12-02 map_01~10；商店六角較小，所以內徑取 36）。同欄可能有不連到火車的節點，只認亮的。
LIT_RING = (36, 70)
LIT_MIN_V = 85  # live run 13 Floor 3（橘色亮背景）：未連到的暗節點 67~72，可達最低 101
# 範本中心不一定是六角中心（live 12/04 紫色樓層 Dregs of the Manor：事件 "?" 範本中心比六角中心高 9，
# 在範本中心量外框 p90＝78 不到門檻，下移 10 量＝102）：上下各偏 10 也量，任一亮就算
LIT_PROBE_DY = (0.0, 10.0, -10.0)


@dataclass(frozen=True)
class MapNode:
    kind: str
    center: tuple[float, float]
    score: float


def train_center(view: View) -> tuple[float, float] | None:
    return view.anchor_center("map.train")


def is_lit(view: View, center: tuple[float, float]) -> bool:
    base = view.frame.base
    h, w = base.shape[:2]
    x0, x1 = max(0, int(center[0]) - LIT_RING[1]), min(w, int(center[0]) + LIT_RING[1] + 1)
    y0, y1 = max(0, int(center[1]) - LIT_RING[1]), min(h, int(center[1]) + LIT_RING[1] + 1)
    patch = base[y0:y1, x0:x1]
    if patch.size == 0:
        return False
    ys, xs = np.mgrid[y0:y1, x0:x1]
    d = np.hypot(xs - center[0], ys - center[1])
    ring = (d >= LIT_RING[0]) & (d <= LIT_RING[1])
    v = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)[..., 2][ring]
    return v.size > 0 and float(np.percentile(v, 90)) >= LIT_MIN_V


GRID_DX = 384.0  # 下一欄節點在火車右側的距離（live map_01/11/14 量得 384~385）
GRID_DY = 320.0  # 同欄上下相鄰節點的間距
GRID_Y_RANGE = (150.0, 900.0)  # 上方 HUD 與下方角色列之外才檢查（被遮住的交給拖曳流程）
GRID_DEDUP = 60.0
TRAIN_NODE_DY = 48.0  # 火車範本中心比它所在節點的中心高約 48（live map_14）


def grid_candidates(view: View, train: tuple[float, float], found: list[MapNode]) -> list[MapNode]:
    """範本認不出的節點（各主題包的戰鬥節點圖示不同，live run 14 WARP Express）：
    在棋盤格位置（火車右側一欄、上中下）檢查外框是否亮起，亮的當作 kind="lit"（未知類型但可走）。"""
    out = []
    for k in (-1, 0, 1):
        c = (train[0] + GRID_DX, train[1] + TRAIN_NODE_DY + k * GRID_DY)
        if not GRID_Y_RANGE[0] <= c[1] <= GRID_Y_RANGE[1]:
            continue
        if any(abs(n.center[0] - c[0]) < GRID_DEDUP and abs(n.center[1] - c[1]) < GRID_DEDUP for n in found):
            continue
        if is_lit(view, c):
            out.append(MapNode("lit", c, 0.0))
    return out


def next_nodes(view: View) -> tuple[tuple[float, float] | None, list[MapNode]]:
    """回傳 (火車中心, 下一欄節點們，由上而下)。看不到火車回 (None, [])。"""
    train = train_center(view)
    if train is None:
        return None, []
    found: list[MapNode] = []
    for kind, tid, thr in NODE_TEMPLATES:
        for m in view.find_all(tid, threshold=thr):
            cx, cy = m.center
            if not (MIN_DX <= cx - train[0] <= MAX_DX) or abs(cy - train[1]) > MAX_DY:
                continue
            if not any(is_lit(view, (float(cx), float(cy) + dy)) for dy in LIT_PROBE_DY):
                continue
            found.append(MapNode(kind, (float(cx), float(cy)), m.score))
    found += grid_candidates(view, train, found)
    if not found:
        return train, []
    left = min(n.center[0] for n in found)
    column = [n for n in found if n.center[0] - left <= COLUMN_TOL]
    return train, sorted(column, key=lambda n: n.center[1])
