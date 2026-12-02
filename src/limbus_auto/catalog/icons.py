"""飾品圖示下載（圖示版權屬 Project Moon，不進 repo，可隨時重抓）。"""
from __future__ import annotations

from pathlib import Path

from .client import WikiClient


def downloadGiftIcons(client: WikiClient, gifts: list[dict], out_dir: Path) -> dict:
    """依 gift['image'] 取 imageinfo URL 下載，存成 <gift_id>.png。回傳 {downloaded, files, missing}。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    urls = client.image_urls(sorted({g["image"] for g in gifts}))
    blobs: dict[str, bytes] = {}
    missing: list[str] = []
    saved = 0
    for g in gifts:
        fn = g["image"]
        if fn not in urls:
            missing.append(g["id"])
            continue
        if fn not in blobs:
            blobs[fn] = client.get_bytes(urls[fn])
        (out_dir / f"{g['id']}.png").write_bytes(blobs[fn])
        saved += 1
    return {"downloaded": saved, "files": len(blobs), "missing": missing}
