from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from limbus_auto.domain.models import Observation
from limbus_auto.imaging.context import FrameContext
from limbus_auto.imaging.frame import Frame
from limbus_auto.imaging.templates import Match


class Sensor(Protocol):
    def observe(self, ctx: FrameContext) -> Observation: ...
    def find(self, ctx: FrameContext, anchor_id: str) -> Match | None: ...


@dataclass(frozen=True)
class View:
    """控制器每步交給工作流的唯讀視圖：同一幀的 Frame／Observation／同幀快取。"""

    frame: Frame
    obs: Observation
    ctx: FrameContext
    sensor: Sensor

    @property
    def scene(self) -> str:
        return self.obs.scene

    def anchor_box(self, anchor_id: str) -> tuple[int, int, int, int] | None:
        """錨點命中框（base 座標）。先看 Observation 證據，再向 sensor 補查（同幀快取）。"""
        for hits in self.obs.evidence.get("hits", {}).values():
            for h in hits:
                if h.get("anchor") == anchor_id and "box" in h:
                    x, y, w, hh = h["box"]
                    return int(x), int(y), int(w), int(hh)
        m = self.sensor.find(self.ctx, anchor_id)
        return None if m is None else m.box

    def find_all(self, anchor_id: str, **kw) -> list[Match]:
        """同一範本的所有命中（多個節點／卡片用）；sensor 不支援時回空。"""
        fn = getattr(self.sensor, "find_all", None)
        return [] if fn is None else fn(self.ctx, anchor_id, **kw)

    def ocr(self, rect, min_score: float = 0.4) -> list:
        """rect（base 座標 x,y,w,h）內的 OCR 文字行；sensor 不支援 OCR 時回空。"""
        fn = getattr(self.sensor, "ocr_read", None)
        return [] if fn is None else fn(self.ctx, rect, min_score)

    def has(self, anchor_id: str) -> bool:
        return self.anchor_box(anchor_id) is not None

    def anchor_center(self, anchor_id: str) -> tuple[float, float] | None:
        box = self.anchor_box(anchor_id)
        if box is None:
            return None
        x, y, w, h = box
        return x + w / 2, y + h / 2
