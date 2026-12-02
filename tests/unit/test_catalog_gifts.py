from limbus_auto.catalog.gifts import (applyFusion, buildNameIndex, normalizeKeyword,
                                        parseFusion, parseGifts, slugify)

LUA = '''return {
	--MD1
	["Dust to Dust"] = { name = "Dust to Dust", desc = "Inflict {{StatusEffect|Burn|d}}", sin = "sloth", tier = "III", cost = 231, category = "Burn", upgrade = 2 },
	["Dust to Dust+"] = { name = "Dust to Dust", sin = "sloth", tier = "III", cost = 231, category = "Burn", imgname = "Dust to Dust" },
	["Dust to Dust (Legacy)"] = { name = "Dust to Dust", sin = "sloth", tier = "I", cost = 102 },
	["Disk Fragment"] = { name = "Disk Fragment", sin = "gluttony", tier = "III", cost = 265, upgrade = 0 },
	["Secret Cookbook"] = { name = "Secret Cookbook", sin = "lust", tier = "I", cost = 100, category = "Charge" },
}'''

FUSION = '''{|
|-
| rowspan="3"|Burn
|{{GiftTT|Dust to Dust}}{{ItemHeader|sloth|Dust to Dust}}
|{{GiftTT|Disk Fragment}}{{ItemHeader|gluttony|Disk Fragment}}
|
|style="x"|{{GiftTT|Secret Cookbook}}{{ItemHeader|lust|Secret Cookbook}}
|-
|{{GiftTT|Nonexistent}}
|{{GiftTT|Secret Cookbook}}
|}'''


def test_slugify_marks_upgrades_and_strips_apostrophes():
    assert slugify("Hellterfly’s Dream++") == "hellterflys_dream_plus2"
    assert slugify("Dust to Dust (Legacy)") == "dust_to_dust_legacy"


def test_unknown_or_missing_category_becomes_other():
    assert normalizeKeyword(None) == "other"
    assert normalizeKeyword("Charge") == "charge"
    assert normalizeKeyword("Weird") == "other"


def test_parse_gifts_extracts_core_fields():
    g = {x["id"]: x for x in parseGifts(LUA)}
    d = g["dust_to_dust"]
    assert (d["sin"], d["tier"], d["cost"], d["keyword"]) == ("sloth", "III", 231, "burn")
    assert d["max_upgrade"] == 2
    assert d["image"] == "Dust to Dust Gift.png"
    assert d["section"] == "MD1"
    assert "Burn" in d["desc"] and "{{" not in d["desc"]


def test_upgraded_variant_links_back_to_base():
    g = {x["id"]: x for x in parseGifts(LUA)}
    up = g["dust_to_dust_plus1"]
    assert up["base_id"] == "dust_to_dust" and up["upgrade_level"] == 1


def test_legacy_flag_and_other_keyword():
    g = {x["id"]: x for x in parseGifts(LUA)}
    assert g["dust_to_dust_legacy"]["legacy"] is True
    assert g["disk_fragment"]["keyword"] == "other"


def test_name_index_prefers_current_base_over_legacy_and_upgrades():
    idx = buildNameIndex(parseGifts(LUA))
    assert idx["Dust to Dust"] == "dust_to_dust"
    assert idx["Dust to Dust (Legacy)"] == "dust_to_dust_legacy"


def test_fusion_last_cell_is_result_and_unknown_rows_are_reported():
    gifts = parseGifts(LUA)
    recipes, unknown = parseFusion(FUSION, buildNameIndex(gifts))
    assert recipes == [{"result": "secret_cookbook", "materials": ["dust_to_dust", "disk_fragment"]}]
    assert unknown == ["Nonexistent"]
    applyFusion(gifts, recipes)
    cook = next(g for g in gifts if g["id"] == "secret_cookbook")
    assert cook["fusable"] is True
    assert cook["fusion_recipes"] == [["dust_to_dust", "disk_fragment"]]
