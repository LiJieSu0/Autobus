from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import tomli_w

SCHEMA_VERSION = 1
REWARD_CARD_KINDS = ("ego_gift", "cost", "ego_resource", "other")
KEYWORDS = ("charge", "tremor", "bleed", "burn", "rupture", "sinking", "poise", "slash", "pierce", "blunt")
# 權重表可用的鍵：10 個關鍵字、keywordless（無關鍵字飾品）、other（沒列出的關鍵字；也是 keywordless 未設定時的預設）
WEIGHT_KEYS = KEYWORDS + ("keywordless", "other")


def keyword_weight(weights: dict[str, int], keyword: str | None) -> int:
    """飾品／選項的關鍵字 → 權重。catalog 的無關鍵字飾品記為 "other"，事件說明讀到的是 "keywordless"。"""
    other = weights.get("other", 0)
    if keyword in (None, "", "other", "keywordless"):
        return weights.get("keywordless", other)
    return weights.get(keyword, other)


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
    theme_blacklist: list[str] = field(default_factory=lambda: [
            # 使用者 2026-12-04：普牢避開的主題包；排越前面越危險（全是黑名單又不能重整時，選最後面的）
            "The Wedge in the Wake of Dawnbreak", "Nocturnal Sweeping", "Spring Cultivation",
            "Yield My Flesh to Claim Their Bones", "Automated Factory", "Vain Pride", "Insignificant Envy",
            "Crawling Abyss", "Murder on the WARP Express", "Hatred and Despair", "The Dusk of Amber",
        ])
    theme_whitelist: list[str] = field(default_factory=list)
    event_overrides: dict[str, str] = field(default_factory=dict)
    reward_card_preference: list[str] = field(
        default_factory=lambda: ["ego_gift", "cost", "ego_resource", "other"]
    )  # 戰後獎勵卡類型偏好（前者優先）；認不出卡型時維持第一張
    starlight_picks: list[int] = field(default_factory=lambda: [1, 2, 3, 4])  # 星光：上排由左數第幾張
    shop_heal: bool = False  # 打完一層會回滿，預設不治療（使用者 2026-12-02）
    defeat_auto_settle: bool = True  # 戰敗（全員死亡）時不停止：Accept results → 正常結算（使用者 2026-12-04）；絕不按 Retry
    shop_buy_other: bool = True  # 關鍵字飾品買完後，剩錢買其他飾品
    shop_refresh_max: int = 3  # 一般 Refresh 每家商店最多次數
    theme_refresh_max: int = 3  # 主題包三張都是黑名單時，每輪最多按幾次 Refresh（開場星光 1-4 給 3 次，使用者 2026-12-04）
    shop_keyword_refresh_min_cost: int = 600  # Cost 至少這麼多才用一次 Keyword Refresh
    act_delay: list[float] = field(default_factory=lambda: [0.5, 1.3])  # 每個動作後隨機停頓秒數 [min, max]
    takeover_resume_sec: float = 3.0  # 真人接管後停止操作幾秒自動繼續；0 = 只手動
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
    unknown = sorted(set(s.keyword_weights) - set(WEIGHT_KEYS))
    if unknown:
        raise ConfigError(f"keyword_weights has unknown keys: {unknown}")
    if s.team_slot < 1:
        raise ConfigError("team_slot must be >= 1")
    if sorted(set(s.reward_card_preference) - set(REWARD_CARD_KINDS)):
        raise ConfigError(f"reward_card_preference has unknown kinds: {s.reward_card_preference}")
    if s.runs < 1:
        raise ConfigError("runs must be >= 1")
    if any(not 1 <= n <= 10 for n in s.starlight_picks):
        raise ConfigError(f"starlight_picks must be card numbers 1..10: {s.starlight_picks}")
    if len(s.act_delay) != 2 or not 0 <= s.act_delay[0] <= s.act_delay[1]:
        raise ConfigError(f"act_delay must be [min, max] with 0 <= min <= max: {s.act_delay}")
    if not isinstance(s.takeover_resume_sec, (int, float)) or isinstance(s.takeover_resume_sec, bool) or s.takeover_resume_sec < 0:
        raise ConfigError(f"takeover_resume_sec must be >= 0: {s.takeover_resume_sec!r}")
    if s.shop_refresh_max < 0:
        raise ConfigError("shop_refresh_max must be >= 0")
    if s.theme_refresh_max < 0:
        raise ConfigError("theme_refresh_max must be >= 0")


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
