"""測試共用的合成影像與範本庫工具。"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from limbus_auto.imaging.imageio import write_image
from limbus_auto.imaging.templates import TemplateLibrary


def pattern(w=40, h=30, color=(200, 60, 60), seed=1):
    """有結構的合成圖樣（隨機色塊），確保相關係數有意義。"""
    rng = np.random.default_rng(seed)
    small = rng.integers(0, 255, (6, 8), dtype=np.uint8)
    gray = cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)
    img = np.zeros((h, w, 3), np.uint8)
    for c in range(3):
        img[:, :, c] = (gray.astype(np.float32) / 255 * color[c]).astype(np.uint8)
    return img


def canvas(*placements, bg=20):
    img = np.full((1080, 1920, 3), bg, np.uint8)
    for tmpl, (x, y) in placements:
        h, w = tmpl.shape[:2]
        img[y:y + h, x:x + w] = tmpl
    return img


def make_library(tmp_path: Path, templates: dict[str, tuple[np.ndarray, dict]]) -> TemplateLibrary:
    entries = {}
    for logical_id, (img, extra) in templates.items():
        cat, name = logical_id.split(".")
        rel = f"shared/{cat}/{name}.png"
        (tmp_path / "shared" / cat).mkdir(parents=True, exist_ok=True)
        write_image(tmp_path / rel, img)
        entries[logical_id] = {
            "language": "shared", "category": cat, "file": rel,
            "threshold": extra.get("threshold", 0.8), "roi": extra.get("roi", [0, 0, 1920, 1080]),
        }
    (tmp_path / "manifest.json").write_text(json.dumps({"templates": entries}), encoding="utf-8")
    return TemplateLibrary(tmp_path, "en")
