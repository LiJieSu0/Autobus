from __future__ import annotations

import json
import platform
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from limbus_auto.imaging.imageio import write_image


MAX_KEYFRAMES = 2000
KEYFRAME_SIZE = (960, 540)


class Trace:
    """結構化事件（JSONL）＋影像環形緩衝；失敗時落地到 traces/<run_id>/。"""

    def __init__(self, run_id: str, root: Path | str = "traces", max_frames: int = 30,
                 versions: dict | None = None, clock=time.monotonic, max_keyframes: int = MAX_KEYFRAMES,
                 on_event: Callable[[dict], None] | None = None) -> None:
        self.run_id = run_id
        self.dir = Path(root) / run_id
        self._events: list[dict] = []
        self._frames: deque[tuple[int, float, np.ndarray]] = deque(maxlen=max_frames)
        self._versions = versions or {}
        self._clock = clock
        self._lock = threading.Lock()
        self._max_keyframes = max_keyframes
        self._keyframes = 0
        self._on_event = on_event

    def event(self, kind: str, **fields) -> None:
        with self._lock:
            rec = {"t": self._clock(), "seq": len(self._events), "kind": kind, **fields}
            self._events.append(rec)
            cb = self._on_event
        if cb is not None:
            try:
                cb(rec)
            except Exception:
                pass

    @property
    def last_seq(self) -> int:
        with self._lock:
            return len(self._events) - 1

    def keyframe(self, label: str, image: np.ndarray) -> Path | None:
        """關鍵幀：場景切換／每個決策動作各存一張縮圖（JPEG 960x540）到 <run>/keyframes/，檔名帶事件序號。
        立即寫檔（即使行程被砍也留得住）；最多 max_keyframes 張，超過就不再存。失敗不影響執行。"""
        with self._lock:
            if self._keyframes >= self._max_keyframes:
                return None
            self._keyframes += 1
            seq = len(self._events) - 1
        slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", label)[:60].strip("_") or "frame"
        path = self.dir / "keyframes" / f"{seq:06d}_{slug}.jpg"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            small = cv2.resize(image, KEYFRAME_SIZE, interpolation=cv2.INTER_AREA)
            ok, buf = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if not ok:
                return None
            path.write_bytes(buf.tobytes())
        except OSError:
            return None
        return path

    def save_image(self, label: str, image: np.ndarray, *, subdir: str = "stuck", ext: str = ".png") -> Path | None:
        """立即存一張全尺寸截圖（卡住/例外證據用），失敗不影響執行。"""
        with self._lock:
            seq = len(self._events) - 1
        slug = re.sub(r"[^A-Za-z0-9_.-]+", "_", label)[:60].strip("_") or "frame"
        path = self.dir / subdir / f"{seq:06d}_{slug}{ext}"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if not write_image(path, image):
                return None
        except OSError:
            return None
        return path

    def add_frame(self, frame_id: int, image: np.ndarray) -> None:
        with self._lock:
            self._frames.append((frame_id, self._clock(), image))

    @property
    def frame_ids(self) -> list[int]:
        with self._lock:
            return [f[0] for f in self._frames]

    @property
    def events(self) -> list[dict]:
        with self._lock:
            return list(self._events)

    def dump(self, reason: str) -> Path:
        """失敗落地到獨立子目錄 traces/<run_id>/dump_NNN/：事件 JSONL、環形緩衝內所有幀、
        manifest.json（replay 依此讀幀）、info.json（版本資訊）。每次 dump 互不覆蓋。"""
        with self._lock:
            events, frames = list(self._events), list(self._frames)
        out = self._new_dump_dir()
        frame_dir = out / "frames"
        frame_dir.mkdir()
        names = []
        for fid, _ts, img in frames:
            name = f"frames/{fid:06d}.png"
            if not write_image(out / name, img):
                raise OSError(f"write_image failed: {out / name}")
            names.append(name)
        with open(out / "events.jsonl", "w", encoding="utf-8") as f:
            for e in events:
                f.write(json.dumps(e, ensure_ascii=False, default=str) + "\n")
        (out / "manifest.json").write_text(
            json.dumps({"frames": names, "frame_ids": [f[0] for f in frames]}), encoding="utf-8"
        )
        info = {
            "run_id": self.run_id,
            "reason": reason,
            "python": sys.version,
            "platform": platform.platform(),
            **self._versions,
        }
        (out / "info.json").write_text(
            json.dumps(info, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
        )
        return out

    def _new_dump_dir(self) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        n = len(list(self.dir.glob("dump_*")))
        while True:
            out = self.dir / f"dump_{n:03d}"
            try:
                out.mkdir()
                return out
            except FileExistsError:
                n += 1
