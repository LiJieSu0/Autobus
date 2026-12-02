from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from limbus_auto.domain.models import Candidate, FrameRef, Observation
from limbus_auto.imaging.context import FrameContext
from limbus_auto.imaging.frame import Frame
from limbus_auto.imaging.ocr import OcrEngine
from limbus_auto.imaging.templates import Match, Rect, TemplateMatcher

UNKNOWN = "unknown"
AMBIGUITY_GAP = 0.05  # 同優先級、分數差小於此值視為歧義


@dataclass(frozen=True)
class Anchor:
    id: str
    required: bool = False
    roi: Rect | None = None
    threshold: float | None = None
    scales: tuple[float, ...] = (1.0,)
    color_check: bool = False


@dataclass(frozen=True)
class OcrRule:
    roi: Rect
    any: tuple[str, ...]  # 小寫、無空白的子字串，命中任一即成立
    min_score: float = 0.5


@dataclass(frozen=True)
class SceneDef:
    name: str
    priority: int
    layer: str = "page"  # page | popup（popup 優先級通常較高，彈窗壓過底層頁面）
    anchors: tuple[Anchor, ...] = ()
    min_optional: int = 1  # 非必要錨點至少命中幾個（無非必要錨點時忽略）
    excludes: tuple[str, ...] = ()  # 這些錨點命中時，此場景不成立
    mutex: tuple[str, ...] = ()  # 互斥場景：兩者同時成立視為歧義
    ocr: OcrRule | None = None


@dataclass
class SceneResult:
    scene: SceneDef
    hits: list[Match] = field(default_factory=list)
    ocr_text: str = ""
    matched: bool = False

    @property
    def score(self) -> float:
        if self.hits:
            return sum(h.score for h in self.hits) / len(self.hits)
        return 0.6 if self.matched else 0.0  # OCR 命中給固定中等分數


def _squash(text: str) -> str:
    """小寫並移除空白（RapidOCR 常把英文字間空白吃掉）。"""
    return "".join(text.lower().split())


def _rect(v) -> Rect | None:
    return None if v is None else (int(v[0]), int(v[1]), int(v[2]), int(v[3]))


def load_scene_defs(path: Path | str) -> tuple[SceneDef, ...]:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    defs = []
    for s in data["scene"]:
        anchors = tuple(
            Anchor(
                id=a["id"],
                required=bool(a.get("required", False)),
                roi=_rect(a.get("roi")),
                threshold=a.get("threshold"),
                scales=tuple(a.get("scales", (1.0,))),
                color_check=bool(a.get("color_check", False)),
            )
            for a in s.get("anchors", [])
        )
        ocr = None
        if "ocr" in s:
            o = s["ocr"]
            ocr = OcrRule(_rect(o["roi"]), tuple(_squash(k) for k in o["any"]), float(o.get("min_score", 0.5)))
        defs.append(
            SceneDef(
                name=s["name"],
                priority=int(s["priority"]),
                layer=s.get("layer", "page"),
                anchors=anchors,
                min_optional=int(s.get("min_optional", 1)),
                excludes=tuple(s.get("excludes", ())),
                mutex=tuple(s.get("mutex", ())),
                ocr=ocr,
            )
        )
    return tuple(defs)


class SceneRecognizer:
    """資料驅動的場景辨識：模板錨點（必要／可選／排除）＋可選 OCR 後備。
    所有場景一起評估，依 priority（彈窗高於頁面）再依分數排序；其餘成立者放進 candidates。"""

    def __init__(self, matcher: TemplateMatcher, defs: tuple[SceneDef, ...], ocr: OcrEngine | None = None) -> None:
        self.matcher = matcher
        self.defs = defs
        self.ocr = ocr
        known = {d.name for d in defs}
        for d in defs:
            for m in d.mutex:
                if m not in known:
                    raise ValueError(f"scene {d.name}: unknown mutex scene {m}")
            for a in d.anchors:
                if not matcher.library.has(a.id):
                    raise ValueError(f"scene {d.name}: unknown template {a.id}")

    def _hit(self, ctx: FrameContext, anchor: Anchor) -> Match | None:
        return self.matcher.best(
            ctx,
            anchor.id,
            threshold=anchor.threshold,
            roi=anchor.roi,
            scales=anchor.scales,
            color_check=anchor.color_check,
        )

    def _eval_templates(self, ctx: FrameContext, scene: SceneDef) -> SceneResult:
        res = SceneResult(scene)
        if not scene.anchors:
            return res
        for a in scene.anchors:
            m = self._hit(ctx, a)
            if m is not None:
                res.hits.append(m)
        required = [a for a in scene.anchors if a.required]
        optional = [a for a in scene.anchors if not a.required]
        hit_ids = {h.logical_id for h in res.hits}
        if any(a.id not in hit_ids for a in required):
            return res
        if optional and sum(1 for a in optional if a.id in hit_ids) < scene.min_optional:
            return res
        if not res.hits:
            return res
        if any(self.matcher.best(ctx, ex) is not None for ex in scene.excludes):
            return res
        res.matched = True
        return res

    def _eval_ocr(self, ctx: FrameContext, scene: SceneDef) -> SceneResult:
        res = SceneResult(scene)
        rule = scene.ocr
        if rule is None or self.ocr is None:
            return res
        text = self.ocr.text(ctx, rule.roi, rule.min_score)
        res.ocr_text = text
        low = _squash(text)
        res.matched = any(k in low for k in rule.any)
        return res

    def observe(self, frame_or_ctx: Frame | FrameContext, use_ocr: bool = True) -> Observation:
        ctx = frame_or_ctx if isinstance(frame_or_ctx, FrameContext) else FrameContext(frame_or_ctx)
        frame = ctx.frame
        results = [self._eval_templates(ctx, d) for d in self.defs if d.anchors]
        matched = [r for r in results if r.matched]
        if not matched and use_ocr and self.ocr is not None:
            matched = [r for r in (self._eval_ocr(ctx, d) for d in self.defs if d.ocr) if r.matched]
        matched.sort(key=lambda r: (-r.scene.priority, -r.score))
        ref = FrameRef(frame.frame_id, frame.geometry_version)
        if not matched:
            return Observation(ref, UNKNOWN, (), {"hits": {}, "ambiguous": False})
        top = matched[0]
        others = matched[1:]
        ambiguous = any(
            o.scene.priority == top.scene.priority and top.score - o.score < AMBIGUITY_GAP for o in others
        )
        conflicts = [o.scene.name for o in others if o.scene.name in top.scene.mutex or top.scene.name in o.scene.mutex]
        evidence = {
            "hits": {
                r.scene.name: (
                    [{"anchor": h.logical_id, "box": list(h.box), "score": round(h.score, 4), "scale": h.scale} for h in r.hits]
                    or [{"ocr": r.ocr_text}]
                )
                for r in matched
            },
            "scene_score": round(top.score, 4),
            "ambiguous": ambiguous or bool(conflicts),
            "mutex_conflicts": conflicts,
        }
        candidates = tuple(
            Candidate(id=o.scene.name, label=o.scene.layer, confidence=round(o.score, 4)) for o in others
        )
        return Observation(ref, top.scene.name, candidates, evidence)
