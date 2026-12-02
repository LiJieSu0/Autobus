from __future__ import annotations

from limbus_auto.domain.models import Observation
from limbus_auto.imaging.context import FrameContext
from limbus_auto.imaging.templates import Match
from limbus_auto.perception.scenes import SceneRecognizer


class SceneSensor:
    """把 SceneRecognizer 包成控制器用的 Sensor。"""

    def __init__(self, recognizer: SceneRecognizer, use_ocr: bool = False) -> None:
        self._rec = recognizer
        self._use_ocr = use_ocr

    def observe(self, ctx: FrameContext) -> Observation:
        return self._rec.observe(ctx, use_ocr=self._use_ocr)

    def find(self, ctx: FrameContext, anchor_id: str) -> Match | None:
        return self._rec.matcher.best(ctx, anchor_id)

    def find_all(self, ctx: FrameContext, anchor_id: str, **kw) -> list[Match]:
        return self._rec.matcher.find(ctx, anchor_id, **kw)
