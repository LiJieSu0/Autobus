import json
import shutil
from pathlib import Path

from limbus_auto.config import schema
from limbus_auto.gui.bridge import Bridge

PROFILE = Path(__file__).resolve().parents[2] / "profiles" / "default.toml"

GIFTS = [{"id": f"g{i}", "name": f"Gift {i}", "keyword": "bleed" if i % 2 else "other", "tier": "I", "sin": "wrath",
          "cost": 100 + i, "upgrade_level": 0, "section": "MD1", "desc": f"desc {i}", "image": "x.png"} for i in range(120)]
EVENTS = [{"id": "ev_a", "name": "Alpha Event", "location": "MD1", "options": [{"text": "Take it", "desc": "d"}, {"text": "Leave"}]},
          {"id": "ev_b", "name": "Beta", "options": None}]
THEMES = [{"id": "t1", "name": "Theme One", "floors": [1, 2], "bosses": ["Boss"], "gift_names": ["Gift 1"]}]


def make(tmp_path, with_data=True):
    cat = tmp_path / "catalog"
    cat.mkdir()
    if with_data:
        for k, v in (("gifts", GIFTS), ("events", EVENTS), ("themes", THEMES)):
            (cat / f"{k}.json").write_text(json.dumps(v), encoding="utf-8")
    prof = tmp_path / "p.toml"
    shutil.copy(PROFILE, prof)
    return Bridge(lambda *a: None, prof, tmp_path / "traces", catalog_dir=cat), prof


def test_browse_paging_and_search(tmp_path):
    b, _ = make(tmp_path)
    r = b.catalog_browse("gifts", "", 0, 50)
    assert r["ok"] and r["total"] == 120 and len(r["rows"]) == 50
    assert "image" not in r["rows"][0] and "_hay" not in r["rows"][0]  # 不回圖示檔名與內部欄位
    assert len(b.catalog_browse("gifts", "", 100, 50)["rows"]) == 20
    assert b.catalog_browse("gifts", "GIFT 7", 0, 50)["total"] == 11  # 7, 70-79 不分大小寫
    assert b.catalog_browse("gifts", "zzz")["rows"] == []
    assert b.catalog_browse("gifts", "", 0, 9999)["rows"].__len__() == 120  # limit 上限 200
    ev = b.catalog_browse("events", "alpha")
    assert ev["total"] == 1 and ev["rows"][0]["options"][0]["text"] == "Take it"
    assert b.catalog_browse("events", "leave")["total"] == 1  # 也搜選項文字
    assert b.catalog_browse("events")["rows"][1]["options"] == []
    th = b.catalog_browse("themes", "boss")
    assert th["total"] == 1 and th["rows"][0]["gift_names"] == ["Gift 1"]


def test_browse_bad_input(tmp_path):
    b, _ = make(tmp_path)
    for args in (("../gifts",), ("nope",), (None,), ("gifts", "", -1), ("gifts", "", 0, 0), ("gifts", "", "x"), ("gifts", 5)):
        assert b.catalog_browse(*args)["ok"] is False, args
    b2, _ = make(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, with_data=False)
    assert b2.catalog_browse("gifts")["ok"] is False  # 缺檔
    assert b2.catalog_events()["ok"] is False


def test_browse_corrupt_json(tmp_path):
    b, _ = make(tmp_path)
    (tmp_path / "catalog" / "gifts.json").write_text("{bad", encoding="utf-8")
    assert b.catalog_browse("gifts")["ok"] is False
    (tmp_path / "catalog" / "gifts.json").write_text('{"a": 1}', encoding="utf-8")
    assert b.catalog_browse("gifts")["ok"] is False


def test_catalog_events_list(tmp_path):
    b, _ = make(tmp_path)
    r = b.catalog_events()
    assert r["ok"] and [e["id"] for e in r["events"]] == ["ev_a", "ev_b"]
    assert r["events"][0]["options"] == ["Take it", "Leave"]


def test_save_new_strategy_fields(tmp_path):
    b, prof = make(tmp_path)
    r = b.save_settings({"shop_heal": True, "shop_buy_other": False, "shop_refresh_max": 0,
                         "shop_keyword_refresh_min_cost": 0, "starlight_picks": [5, 1],
                         "event_overrides": {"ev_a": "Take it", "Beta": "2"},
                         "notify_toast": False, "notify_sound": False})
    assert r["ok"], r
    s = schema.load(prof)
    assert (s.shop_heal, s.shop_buy_other, s.shop_refresh_max, s.shop_keyword_refresh_min_cost) == (True, False, 0, 0)
    assert s.starlight_picks == [5, 1] and s.event_overrides == {"ev_a": "Take it", "Beta": "2"}
    assert (s.notify_toast, s.notify_sound) == (False, False)


def test_save_new_fields_rejects_bad_values_without_writing(tmp_path):
    b, prof = make(tmp_path)
    before = prof.read_text(encoding="utf-8")
    for bad in ({"shop_refresh_max": -1}, {"shop_keyword_refresh_min_cost": -5}, {"shop_refresh_max": "3"}, {"shop_heal": 1}, {"starlight_picks": [0]},
                {"starlight_picks": [11]}, {"starlight_picks": ["1"]}, {"starlight_picks": [True]}, {"starlight_picks": 3},
                {"event_overrides": {"a": 1}}, {"event_overrides": {"a": ""}}, {"event_overrides": {"": "x"}},
                {"event_overrides": ["a"]}, {"notify_toast": "yes"}, {"shop_keyword_refresh_min_cost": 1.5}):
        assert b.save_settings(bad)["ok"] is False, bad
    assert prof.read_text(encoding="utf-8") == before
