from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from limbus_auto.domain.states import TerminationReason

DEFAULT_SCENE_LIMITS = {"unknown": 20.0, "loading": 90.0, "battle_active": 900.0}


@dataclass(frozen=True)
class Verdict:
    reason: TerminationReason
    detail: str


class ProgressMonitor:
    """語意進展：同一場景停留期限、同一動作重複上限、短循環（A→B→A→B…）偵測。
    scene 改變才算「有進展」的起點；時間用注入的時鐘（測試用虛擬時鐘）。"""

    def __init__(
        self,
        clock: Callable[[], float],
        scene_limits: dict[str, float] | None = None,
        default_limit: float = 120.0,
        max_repeat: int = 3,
        loop_cycles: int = 3,
        loop_exempt: frozenset[str] = frozenset({"battle_select", "battle_active", "loading", "gift_get"}),
    ) -> None:
        self._clock = clock
        self._limits = {**DEFAULT_SCENE_LIMITS, **(scene_limits or {})}
        self._default = default_limit
        self._max_repeat = max_repeat
        self._cycles = loop_cycles
        self._exempt = loop_exempt
        self.reset()

    def reset(self) -> None:
        self._scene: str | None = None
        self._since = self._clock()
        self._history: list[str] = []
        self._last_action: tuple | None = None
        self._repeat = 0

    def observe(self, scene: str) -> Verdict | None:
        now = self._clock()
        if scene != self._scene:
            self._scene = scene
            self._since = now
            self._last_action, self._repeat = None, 0
            self._history.append(scene)
            del self._history[:-12]
            loop = self._find_loop()
            if loop:
                return Verdict(TerminationReason.UNKNOWN, f"scene_loop:{'->'.join(loop)}")
            return None
        limit = self._limits.get(scene, self._default)
        if now - self._since > limit:
            reason = TerminationReason.UNKNOWN if scene == "unknown" else TerminationReason.TIMEOUT
            return Verdict(reason, f"scene_timeout:{scene}>{limit:g}s")
        return None

    def acted(self, key: tuple) -> Verdict | None:
        """key 通常為 (scene, kind, 目標)；同場景連續相同動作超過上限即判定卡住。"""
        if key == self._last_action:
            self._repeat += 1
        else:
            self._last_action, self._repeat = key, 1
        if self._repeat > self._max_repeat:
            return Verdict(TerminationReason.UNKNOWN, f"repeated_action:{key}")
        return None

    def unacted(self) -> None:
        """上一次 acted 的動作沒送出（被拒絕）：不算重複次數（拒絕次數另由 controller 的 max_rejects 管）。"""
        self._repeat = max(0, self._repeat - 1)

    def _find_loop(self) -> list[str] | None:
        for period in (2, 3):
            n = period * self._cycles
            if len(self._history) < n:
                continue
            tail = self._history[-n:]
            pattern = tail[:period]
            if len(set(pattern)) != period or self._exempt.intersection(pattern):
                continue
            if all(tail[i] == pattern[i % period] for i in range(n)):
                return pattern + [pattern[0]]
        return None
