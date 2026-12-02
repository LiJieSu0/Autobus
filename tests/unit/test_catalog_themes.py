from limbus_auto.catalog.themes import parseEnemyNames, parseFloors, parseNormalThemes

LIST = '''{|
!Theme Pack
|-
|style="background-color:#501d1d"|[[File:The Outcast MD5 Theme Pack.png|150px|link=The Outcast Theme Pack]]<br><big><b>[[The Outcast Theme Pack|<span style="color:#ae241c">The Outcast</span>]]</b></big>
|1F
|1F
|6 nodes
|{{EnBox|8001}}<br/>
{{EnBox|8002}}
|{{MiniGiftTT|Contained Maggots}}{{MiniGiftTT|Ebony Brooch (MD)}}
|-
|style="x"|[[File:Hard Only.png|150px|link=Hard Only Theme Pack]]<br>[[Hard Only Theme Pack|<span>Hard Only</span>]]
| -
|4F-10F
|7 nodes
|{{EnBox|8144}}
| -
|}'''
ENEMY = '''return {
["8001"] = { name = "Ebony Queen's Apple", faction = "x"},
["8002"] = { name = "Second Boss" },
}'''
GIFTS = {"Contained Maggots": "contained_maggots", "Ebony Brooch (MD)": "ebony_brooch_md"}


def test_floor_ranges_expand():
    assert parseFloors("1F-2F") == [1, 2]
    assert parseFloors("3F") == [3]
    assert parseFloors(" -") == []


def test_only_themes_available_in_normal_are_kept():
    themes, _ = parseNormalThemes(LIST, parseEnemyNames(ENEMY), GIFTS)
    assert [t["name"] for t in themes] == ["The Outcast"]


def test_bosses_and_exclusive_gifts_are_linked():
    t = parseNormalThemes(LIST, parseEnemyNames(ENEMY), GIFTS)[0][0]
    assert t["floors"] == [1]
    assert t["bosses"] == ["Ebony Queen's Apple", "Second Boss"]
    assert t["gift_ids"] == ["contained_maggots", "ebony_brooch_md"]


def test_unknown_gift_name_goes_to_warnings():
    _, warnings = parseNormalThemes(LIST, {}, {})
    assert any("Contained Maggots" in w for w in warnings)
