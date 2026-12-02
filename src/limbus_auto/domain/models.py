from dataclasses import dataclass, field


@dataclass(frozen=True)
class FrameRef:
    frame_id: int
    geometry_version: int


@dataclass(frozen=True)
class Candidate:
    id: str
    label: str = ""
    box: tuple[int, int, int, int] | None = None  # base 座標 x,y,w,h
    confidence: float = 0.0


@dataclass(frozen=True)
class Observation:
    frame: FrameRef
    scene: str = "unknown"
    candidates: tuple[Candidate, ...] = ()
    evidence: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Decision:
    observation: Observation
    chosen: Candidate | None
    reason: str = ""
    scores: dict = field(default_factory=dict)
