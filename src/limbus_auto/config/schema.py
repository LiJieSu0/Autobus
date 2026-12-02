from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import tomli_w

SCHEMA_VERSION = 1
REWARD_CARD_KINDS = ("ego_gift", "cost", "ego_resource", "other")


@dataclass
class Settings:
    schema_version: int = SCHEMA_VERSION
    team_slot: int = 1
    runs: int = 1
    keyword_weights: dict[str, int] = field(
        default_factory=lambda: {"charge": 3, "tremor": 2, "bleed": 1, "other": 0}
    )
    weight_mode: str = "weighted"  # weighted | lexicographic
    route_preference: dict[str, list[str]] = field(
        default_factory=lambda: {"event": ["shop", "normal", "elite"]}
    )
    theme_blacklist: list[str] = field(default_factory=list)
    theme_whitelist: list[str] = field(default_factory=list)
    event_overrides: dict[str, str] = field(default_factory=dict)
    reward_card_preference: list[str] = field(
        default_factory=lambda: ["ego_gift", "cost", "ego_resource", "other"]
    )  # 戰後獎勵卡類型偏好（前者優先）；認不出卡型時維持第一張
    settlement_consume: bool = True
    auto_fit_window: bool = True
    language: str = "en"
    notify_toast: bool = True
    notify_sound: bool = True


class ConfigError(ValueError):
    pass


def validate(s: Settings) -> None:
    if s.schema_version != SCHEMA_VERSION:
        raise ConfigError(f"unsupported schema_version {s.schema_version}")
    if s.weight_mode not in ("weighted", "lexicographic"):
        raise ConfigError(f"weight_mode invalid: {s.weight_mode!r}")
    if s.team_slot < 1:
        raise ConfigError("team_slot must be >= 1")
    if sorted(set(s.reward_card_preference) - set(REWARD_CARD_KINDS)):
        raise ConfigError(f"reward_card_preference has unknown kinds: {s.reward_card_preference}")
    if s.runs < 1:
        raise ConfigError("runs must be >= 1")


def from_dict(data: dict) -> Settings:
    known = {f.name for f in fields(Settings)}
    unknown = set(data) - known
    if unknown:
        raise ConfigError(f"unknown keys: {sorted(unknown)}")
    s = Settings(**data)
    validate(s)
    return s


def loads(text: str) -> Settings:
    return from_dict(tomllib.loads(text))


def dumps(s: Settings) -> str:
    validate(s)
    return tomli_w.dumps(asdict(s))


def load(path: Path | str) -> Settings:
    return loads(Path(path).read_text(encoding="utf-8"))


def save(s: Settings, path: Path | str) -> None:
    Path(path).write_text(dumps(s), encoding="utf-8")
