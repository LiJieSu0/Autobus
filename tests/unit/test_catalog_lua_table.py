from limbus_auto.catalog.lua_table import parseLuaTable, sectionsByKey

LUA = '''return {
	--MD1 / Mirror of the Beginning
	["Hellterfly’s Dream"] = { name = "Hellterfly’s Dream", desc = "A \\"quoted\\" {{StatusEffect|Burn|d}}", sin = "wrath", tier = "II", cost = 198, category = "Burn", upgrade = 2 },
	-- Walpurgisnacht No. 10
	["Perversion+"] = { name = "Perversion", cost = 157, flag = true, imgname = "Perversion" },
}'''


def test_parses_entries_and_scalar_types():
    d = parseLuaTable(LUA)
    assert d["Hellterfly’s Dream"]["cost"] == 198
    assert d["Hellterfly’s Dream"]["category"] == "Burn"
    assert d["Perversion+"]["flag"] is True


def test_unescapes_quotes_in_strings():
    d = parseLuaTable(LUA)
    assert d["Hellterfly’s Dream"]["desc"].startswith('A "quoted"')


def test_comment_lines_do_not_break_parsing():
    assert len(parseLuaTable(LUA)) == 2


def test_sections_follow_nearest_preceding_comment():
    s = sectionsByKey(LUA)
    assert s["Hellterfly’s Dream"] == "MD1 / Mirror of the Beginning"
    assert s["Perversion+"] == "Walpurgisnacht No. 10"
