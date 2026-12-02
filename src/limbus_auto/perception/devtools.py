"""detect／watch 的實作（只截圖與辨識，不送任何輸入）。由 limbus_auto.dev 呼叫。"""
from __future__ import annotations

import dataclasses
import json
import time
from pathlib import Path

import cv2

from limbus_auto.domain.models import Observation
from limbus_auto.imaging.context import FrameContext
from limbus_auto.imaging.frame import Frame
from limbus_auto.imaging.frame_source import frame_from_image
from limbus_auto.imaging.imageio import read_image, write_image
from limbus_auto.perception.factory import build_recognizer
from limbus_auto.perception.scenes import UNKNOWN, SceneRecognizer

CAPTURES = Path("captures")


def observation_to_dict(obs: Observation) -> dict:
    return {
        "frame_id": obs.frame.frame_id,
        "geometry_version": obs.frame.geometry_version,
        "scene": obs.scene,
        "candidates": [dataclasses.asdict(c) for c in obs.candidates],
        "evidence": obs.evidence,
    }


def draw_observation(base_bgr, obs: Observation):
    """在 base 影像上畫出命中錨點框與場景標題。"""
    img = base_bgr.copy()
    for scene, hits in obs.evidence.get("hits", {}).items():
        chosen = scene == obs.scene
        color = (0, 255, 0) if chosen else (0, 165, 255)
        for h in hits:
            if "box" not in h:
                continue
            x, y, w, hh = h["box"]
            cv2.rectangle(img, (x, y), (x + w, y + hh), color, 2)
            cv2.putText(img, f'{h["anchor"]} {h["score"]:.2f}', (x, max(14, y - 6)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    title = f"scene={obs.scene}" + (" AMBIGUOUS" if obs.evidence.get("ambiguous") else "")
    cv2.rectangle(img, (0, 0), (760, 40), (0, 0, 0), -1)
    cv2.putText(img, title, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                (0, 0, 255) if obs.scene == UNKNOWN else (0, 255, 0), 2, cv2.LINE_AA)
    return img


def describe(obs: Observation) -> str:
    parts = [obs.scene]
    for scene, hits in obs.evidence.get("hits", {}).items():
        names = ",".join(h.get("anchor", "ocr") for h in hits)
        parts.append(f"  {scene}: {names}")
    if obs.candidates:
        parts.append("  candidates: " + ", ".join(f"{c.id}({c.confidence})" for c in obs.candidates))
    if obs.evidence.get("ambiguous"):
        parts.append("  AMBIGUOUS")
    return "\n".join(parts)


def grab_frame(win, frame_id: int) -> Frame | None:
    """只截圖（PrintWindow，失敗退 mss）；不點擊、不按鍵。"""
    from limbus_auto.platform.windows.capture import MssCapture, PrintWindowCapture

    if not win.find():
        return None
    cap = PrintWindowCapture(win).capture()
    if not cap.ok:
        cap = MssCapture(win).capture()
    if not cap.ok:
        print(f"capture failed: {cap.error}")
        return None
    return Frame(frame_id, time.monotonic(), cap.snapshot, cap.image)


def run_detect(source: str | None, live: bool, win) -> int:
    rec = build_recognizer()
    if live:
        frame = grab_frame(win, 0)
        if frame is None:
            print("game window not found / capture failed")
            return 1
    else:
        if not source:
            print("need a PNG path or --live")
            return 2
        img = read_image(source)
        if img is None:
            print(f"cannot read {source}")
            return 2
        frame = frame_from_image(img)
    t0 = time.perf_counter()
    ctx = FrameContext(frame)
    obs = rec.observe(ctx)
    ms = (time.perf_counter() - t0) * 1000
    print(describe(obs))
    print(f"({ms:.0f} ms)")
    CAPTURES.mkdir(exist_ok=True)
    out = CAPTURES / "detect.png"
    write_image(out, draw_observation(ctx.base, obs))
    print(f"-> {out}")
    return 0


def run_watch(win, interval: float, minutes: float, rec: SceneRecognizer | None = None) -> int:
    rec = rec or build_recognizer()
    stamp = time.strftime("%Y%m%d_%H%M%S")
    out = CAPTURES / f"watch_{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + minutes * 60
    frames: list[str] = []
    rows: list[dict] = []
    n = 0
    print(f"watching every {interval}s for {minutes} min -> {out} (screenshot only, no input)")
    while time.monotonic() < deadline:
        t_loop = time.monotonic()
        frame = grab_frame(win, n)
        if frame is None:
            print(f"[{n:03d}] no frame")
            time.sleep(interval)
            continue
        t0 = time.perf_counter()
        obs = rec.observe(frame)
        ms = (time.perf_counter() - t0) * 1000
        name = f"frame_{n:04d}.png"
        write_image(out / name, frame.raw)
        d = observation_to_dict(obs)
        d["file"] = name
        d["unknown"] = obs.scene == UNKNOWN
        d["recognize_ms"] = round(ms)
        (out / f"obs_{n:04d}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        frames.append(name)
        rows.append({"file": name, "scene": obs.scene, "unknown": d["unknown"], "ambiguous": obs.evidence.get("ambiguous", False)})
        mark = "  <<< UNKNOWN" if d["unknown"] else ""
        print(f"[{n:04d}] {obs.scene}{mark} ({ms:.0f} ms)")
        n += 1
        time.sleep(max(0.0, interval - (time.monotonic() - t_loop)))
    scenes: dict[str, int] = {}
    for r in rows:
        scenes[r["scene"]] = scenes.get(r["scene"], 0) + 1
    manifest = {
        "frames": frames,
        "observations": rows,
        "summary": {"total": n, "unknown": scenes.get(UNKNOWN, 0), "scenes": scenes},
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"done: {n} frames, unknown={scenes.get(UNKNOWN, 0)}, scenes={scenes}")
    return 0
