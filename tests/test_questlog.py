"""Text exactly as the OCR returned it from a real, half-finished quest log."""
import pytest

from honeyloop.questlog import Line, Log, giver_of, objective
from honeyloop.quests import State


@pytest.mark.parametrize("text,want", [
    ("Collect57.000.000Pollenfromthe SunflowerField.7.152.980/57.000.000", ("collect", "sunflower", False)),
    ("Collect10.oooPollenfromtheSunflower Field.Complete!", ("collect", "sunflower", True)),
    ("Collect4.000.000.000WhitePollen 1.923.917/4.000.000.000", ("collect", "white", False)),
    ("Collect10.000.000Pollenfromthe PumpkinPatch.5.760/10.000.000", ("collect", "pumpkin", False)),
    ("Collect100.000,000Pollenfromt thePine TreeForest. 77,700,688/100,000,000", ("collect", "pinetree", False)),
    ("Collect 100,000,000 Pollen from the Strawberr Field. 80,000,000/100,000,000", ("collect", "strawberry", False)),
    ("Collect57.000.000Pollenfrom the DandelionField.39.022,080/ /57,000.000", ("collect", "dandelion", False)),
    ("Collect 500 Pollen. 500/500", ("collect", "any", True)),
    ("Collect4.000.000GoofromtheBlue FlowerField.3.618/4.000.000", ("goo", "blueflower", False)),
])
def test_pollen_objectives(text, want):
    o = objective(text)
    assert (o.action, o.target, o.done) == want


@pytest.mark.parametrize("text", [
    "Collect 2 Hours of Satisfying Nectar. (0%)", "Match80PairsinMemoryMatchGames. 9/80"])
def test_things_we_cannot_farm_are_not_fields(text):
    o = objective(text)
    assert o.action == "other" and not o.done


def test_titles():
    assert objective("BrownBear:Sun-Dand") is None
    assert giver_of("BrownBear:Sun-Dand") == "brown" and giver_of("BuckoBee:Clean-up") == "bucko"
    assert giver_of("PolarBear'sBeesmasFeast") == "other"


def page(*texts, top=20):
    """Each text gets its own box; "|" splits it over two lines."""
    out = []
    for i, t in enumerate(texts):
        for j, part in enumerate(t.split("|")):
            y = top + 50 * i + 16 * j
            out.append(Line(part, y, y + 14))
    return out


SUN = "Collect57.000.000Pollenfromthe|SunflowerField.7.152.980/57.000.000"
DAND = "Collect57.000.000Pollenfromthe|DandelionField.Complete!"


def test_quest_split_over_two_pages():
    log = Log()
    assert log.add(page("BrownBear:Sun-Dand", SUN), 800)
    assert log.add(page(SUN, DAND, "HoneyBee'sHoneyHunt", "Collect9.oo0HoneyTokens.|2.174/9.000"), 800)
    assert not log.add(page(DAND), 800)
    log.ended = True
    brown, black = log.result(["brown", "black"])
    assert brown.state is State.ACTIVE
    assert [(o.target, o.done) for o in brown.objectives] == [("sunflower", False), ("dandelion", True)]
    assert black.state is State.MISSING


def test_half_visible_box_waits_for_the_next_page():
    log = Log()
    log.add(page("BrownBear:Sun-Dand", SUN, DAND, top=20), 140)
    assert len(log.quests["BrownBear:Sun-Dand"]) == 1


def test_menu_that_never_opened_is_unreadable_not_missing():
    assert Log().result(["brown"])[0].state is State.UNREADABLE
    log = Log()
    log.add(page("BrownBear:Sun-Dand", SUN), 800)  # stopped before the end of the list
    assert {q.giver: q.state for q in log.result(["brown", "black"])}["black"] is State.UNREADABLE


def test_stops_scrolling_once_the_wanted_quests_are_complete_on_screen():
    log = Log()
    log.add(page("BrownBear:Sun-Dand", SUN), 800)
    assert not log.found_all(["brown"])  # more objectives may follow below
    log.add(page(SUN, DAND, "HoneyBee'sHoneyHunt", "Collect9.oo0HoneyTokens.|2.174/9.000"), 800)
    assert log.found_all(["brown"]) and not log.found_all(["brown", "black"])


def test_story_quests_without_the_bears_name_are_still_recognised():
    assert giver_of("You Blue It") == "black" and giver_of("SunflowerStart") == "black"
    assert giver_of("Y0u BlueIt") == "black"
    assert giver_of("Honey Bee's Honey Hunt") != "black" and giver_of("Brown Bear: Sun-Dand") == "brown"


def test_finished_quest_that_says_who_to_talk_to_is_complete():
    log = Log()
    texts = ["You BlueIt", "Collect350.000.000BluePollen. Complete! Talk to Black Bear.",
             "Collect 10.000.00oPollenfrom theAnt Field.Complete!Talk toBlack Bear."]
    log.add([Line(t, 40 * i + 10, 40 * i + 30) for i, t in enumerate(texts)], 1000)
    log.ended = True
    assert [q.state for q in log.result(["black"])] == [State.COMPLETE]


def test_a_gift_for_another_bear_is_not_a_goal_of_this_quest():
    log = Log()
    log.add([Line("Getting Stumped", 40, 60), Line("Obtain 1 Lightning Sticker to give to Science Bear. 0/1", 80, 100),
             Line("Collect 300,000,000 Pollen from the Stump Field. 5/300,000,000", 120, 140)], 900)
    (goals,) = log.quests.values()
    assert [o.target for o in goals.values()] == ["stump"]


def test_two_quests_that_want_the_same_field_are_not_mixed_up():
    def page(*texts):
        return [Line(t, 20 + 40 * n, 36 + 40 * n) for n, t in enumerate(texts)]
    clover = "Collect 4OOoO Pollen from the CloverField 0/40.000"
    log = Log()
    log.add(page("Polar Bear: Exotic Salad", "Collect 60.000 Pollen from the Rose Field Complete!", clover, "Sway Away",
                 "Collect 50.000.000 Pollen from the Clover Field 4.634.338/50.000.000"), 900)
    log.add(page("Collect 60.000 Pollen from the Rose Field Complete!", clover, "Sway Away",
                 "Collect 50.000.000 Pollen from the Clover Field 4.634.338/50.000.000",
                 "Collect 50.000.000 Pollen from the Sunflower Field 1/50.000.000"), 900)
    log.add(page(clover, "Sway Away", "Collect 50.000.000 Pollen from the Clover Field 4.634.338/50.000.000"), 900)
    need = {t[:5]: {o.target: o.need for o in goals.values() if not o.done} for t, goals in log.quests.items()}
    assert need == {"Polar": {"clover": 40_000}, "Sway ": {"clover": 50_000_000, "sunflower": 50_000_000}}


def test_a_quest_cut_in_two_by_the_page_keeps_its_goal():
    def page(*texts):
        return [Line(t, 20 + 40 * n, 36 + 40 * n) for n, t in enumerate(texts)]
    log = Log()
    log.add(page("Brown Bear: X", "Collect 50.000.000 Pollen from the Clover Field 1/50.000.000", "Polar Bear: Exotic Salad"), 900)
    log.add(page("Collect 40.000 Pollen from the Clover Field 0/40.000"), 900)
    goals = {t[:5]: [o.need for o in g.values()] for t, g in log.quests.items()}
    assert goals == {"Brown": [50_000_000], "Polar": [40_000]}
