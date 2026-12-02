from limbus_auto.catalog.classify import classifyResult
from limbus_auto.catalog.events import parseEventPage

IDX = {"Melted Spring": "melted_spring"}

PAGE = '''{{AbnoInfo
| name=Time Duck
| krtitle=시간오리
| location=[[Mirror of the Lake]]
}}
==Mirror Dungeon Event==
{{AbEvent
|eventname=Mirror Dungeon Event
|story=Whirr-clink.<br>What am I?
|choice1={{Choice
|id=1
|choice=A duck.
|story={{SkillCheck|id=1
|sin1=Sloth
|sin2=Gloom
|adv=9
|disadv=18
|passresult=Cost 50 gained
|failresult=All Allies without the {{StatCon|sinsloth}} lost {{StatCon|splose|15}}!
}}}}
|choice2={{Choice
|id=2
|choice=Leave.
|story=You leave.
|result=Nothing happened.
}}
|choice3={{Choice
|id=3
|choice=Take it.
|result=E.G.O Gift {{StatCon|giftsloth|Melted Spring}} obtained!
}}}}
{{AbEvent
|eventname=Combat Event
|choice1={{Choice|id=1|choice=x|result=Nothing happened.}}
}}'''


def test_only_mirror_dungeon_events_are_extracted():
    evs = parseEventPage("Time Duck", PAGE, IDX)
    assert len(evs) == 1
    assert evs[0]["name"] == "Time Duck" and evs[0]["location"] == "Mirror of the Lake"


def test_options_keep_order_and_text():
    opts = parseEventPage("Time Duck", PAGE, IDX)[0]["options"]
    assert [o["text"] for o in opts] == ["A duck.", "Leave.", "Take it."]


def test_skill_check_fields_parsed():
    chk = parseEventPage("Time Duck", PAGE, IDX)[0]["options"][0]["check"]
    assert chk["sins"] == ["sloth", "gloom"]
    assert (chk["advantage"], chk["disadvantage"]) == (9, 18)


def test_check_pass_and_fail_are_classified_separately():
    o = parseEventPage("Time Duck", PAGE, IDX)[0]["options"][0]
    assert o["pass_result"]["outcome"] == "positive"
    assert o["fail_result"]["outcome"] == "negative"


def test_gift_result_links_gift_id_and_is_positive():
    ev = parseEventPage("Time Duck", PAGE, IDX)[0]
    o = ev["options"][2]
    assert o["check"] is None
    assert o["result"]["gift_ids"] == ["melted_spring"]
    assert o["result"]["outcome"] == "positive"
    assert ev["gift_ids"] == ["melted_spring"]


def test_nothing_happened_is_neutral():
    assert classifyResult("Nothing happened.")["outcome"] == "neutral"


def test_damage_is_negative():
    assert classifyResult("All Allies took {{StatCon|alllose|20}} damage!")["outcome"] == "negative"


def test_gift_lost_counts_as_negative():
    r = classifyResult("E.G.O Gift {{StatCon|giftlust|Twigs}} lost!")
    assert r["outcome"] == "negative"


def test_gain_and_loss_together_is_neutral_but_flags_kept():
    r = classifyResult("All Allies took {{StatCon|alllose|12}} damage! E.G.O Gift {{StatCon|giftgloom|Eldtree Snare}} obtained!")
    assert r["outcome"] == "neutral" and r["gains"] and r["losses"]


def test_page_without_md_event_yields_nothing():
    assert parseEventPage("X", "{{AbEvent|eventname=Combat Event|choice1={{Choice|id=1|choice=a}}}}", IDX) == []
