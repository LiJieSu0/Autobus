from pathlib import Path

import pytest

from limbus_auto.config.schema import ConfigError, Settings, dumps, load, loads, save


def test_default_roundtrip_through_toml(tmp_path):
    s = Settings()
    p = tmp_path / "s.toml"
    save(s, p)
    assert load(p) == s


def test_custom_values_roundtrip():
    s = Settings(team_slot=3, runs=5, weight_mode="lexicographic", theme_blacklist=["x"],
                 event_overrides={"ev1": "opt2"}, language="zh-TW")
    assert loads(dumps(s)) == s


def test_default_weights_match_consensus():
    s = Settings()
    assert s.keyword_weights == {"charge": 3, "tremor": 2, "bleed": 1, "other": 0}
    assert s.settlement_consume and s.auto_fit_window and s.language == "en"


def test_invalid_weight_mode_rejected():
    with pytest.raises(ConfigError):
        dumps(Settings(weight_mode="bogus"))


def test_unknown_key_rejected():
    with pytest.raises(ConfigError):
        loads("schema_version = 1\nnope = 1\n")


def test_future_schema_version_rejected():
    with pytest.raises(ConfigError):
        loads("schema_version = 99\n")


def test_shipped_default_profile_loads():
    root = Path(__file__).resolve().parents[2]
    assert load(root / "profiles" / "default.toml") == Settings(team_slot=2, theme_blacklist=["Automated Factory"])  # 使用者的預設隊伍是第 2 隊
