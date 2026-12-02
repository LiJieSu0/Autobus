from limbus_auto.catalog.wikitext import findTemplates, innerTemplates, plainText


def test_splits_named_and_positional_params():
    t = findTemplates("{{GiftTT|Melted Spring|tc=1}}")[0]
    assert t.name == "GiftTT"
    assert t.positional == ["Melted Spring"]
    assert t.named == {"tc": "1"}


def test_nested_templates_stay_inside_parent_value():
    t = findTemplates("{{A|x={{B|1|2}}|y=3}}")[0]
    assert t.named["x"] == "{{B|1|2}}"
    assert t.named["y"] == "3"


def test_pipe_inside_link_is_not_a_separator():
    t = findTemplates("{{A|[[Page|label]]|k=v}}")[0]
    assert t.positional == ["[[Page|label]]"]


def test_name_filter_is_case_insensitive():
    assert len(findTemplates("{{abevent|a=1}}{{Other}}", "AbEvent")) == 1


def test_inner_templates_finds_deep_levels():
    found = innerTemplates("{{Choice|story={{SkillCheck|adv=9}}}}", "SkillCheck")
    assert found[0].named["adv"] == "9"


def test_plain_text_resolves_statcon_and_breaks():
    s = plainText("E.G.O Gift {{StatCon|giftsloth|Melted Spring}} obtained!<br>All lost {{StatCon|splose|15}}")
    assert s == "E.G.O Gift Melted Spring obtained! All lost 15"


def test_unterminated_template_does_not_crash():
    assert findTemplates("{{A|b") == []
