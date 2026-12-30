"""Hive start, routes from your stats, boosters by quest, planters that are used up."""
import pytest

from honeyloop import travel
from honeyloop.jobs import BOOSTS, JOBS
from honeyloop.quests import Objective, State, reason
from honeyloop.server import Lost
from tests.test_engine import FakeGame, acct, engine, play, quest, want

MINE = {"slot": 5, "kind": "Candy", "fields": ["Clover", "Dandelion"]}


def places(monkeypatch):
    """Every (kind, place) that is travelled to."""
    went = []
    monkeypatch.setattr(travel, "best", lambda kind, place, *a: went.append((kind, place)) or [])
    return went


def test_no_free_hive_means_another_server_not_giving_up():
    g = FakeGame(lambda g: [])
    e = engine(g)
    g.home, g.respawn = False, lambda: False
    with pytest.raises(Lost):
        e.start_at_hive()


def test_types_unlock_the_red_cannon():
    g = FakeGame(lambda g: [])
    e = engine(g)
    e.cfg["auto"].update(bees=True, move_speed=True)
    assert not e.account.red_cannon
    g.read_bees = lambda: [{"bees": 41.0, "types": 39.0}] * 2
    e.measure()
    assert e.account.red_cannon and e.account.bees == 41
    e.cfg["auto"]["red_cannon"] = False  # your own switch wins
    e.use_stats()
    assert not e.account.red_cannon


def test_takes_the_fastest_route_it_can():
    a = acct(41, True)
    fast, slow = travel.best("gtf", "pineapple", a), travel.best("gtf", "pineapple", acct(41))
    assert ["cannon"] in fast and ["cannon"] not in slow
    assert travel.duration(fast, a) < travel.duration(slow, a)
    assert travel.best("gtf", "pineapple", a, {("gtf", "pineapple")}) == slow
    assert ["cannon"] not in travel.best("gtf", "sunflower", a)  # right next to the hives


def test_a_cannon_route_that_fails_is_walked_next_time():
    g = FakeGame(lambda g: [quest(State.ACTIVE, want("Pineapple"))])
    e = engine(g, red_cannon=True, bees=41)
    e.cfg["auto"]["red_cannon"] = False
    e.use_stats()
    g.find_cannon = lambda: False
    assert e.cycle(None) is None
    assert ("gtf", "pineapple") in e.avoid and not e.blocked
    e.cycle(None)
    assert g.visits == ["pineapple"]


@pytest.mark.parametrize("target,job", [("Red", "redboost"), ("Pine Tree", "blueboost"), ("Sunflower", None)])
def test_boosters_only_when_a_quest_needs_them(target, job):
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    e.cfg["jobs"]["on"] = list(BOOSTS)
    got = [t.job.key for t in e.board.due(acct(41), [quest(State.ACTIVE, want(target))])]
    assert got == ([job] if job else [])
    e.cfg["jobs"]["boost_for_quests"] = False
    assert len(e.board.due(acct(41), [])) == 2


def test_the_boosted_field_goes_first_if_it_helps():
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    e.quests = [quest(State.ACTIVE, want("Red"))]
    g.boosted = lambda names: "mushroom"
    assert e.press(JOBS["redboost"], "red") == "used"
    assert e.next_field(None) == "mushroom"
    e.quests = [quest(State.ACTIVE, want("Clover"))]
    assert e.next_field(None) == "clover"
    e.quests, g.time = [quest(State.ACTIVE, want("Red"))], g.time + 901
    assert e.next_field(None) != "mushroom" and e.boosted is None


def test_farms_before_dispensers_and_only_two_a_trip():
    g = FakeGame(lambda g: [])
    e, did = engine(g, bees=41), []
    e.cfg["jobs"]["on"] = ["clock", "blueberry", "strawberry", "spider"]
    e.do = lambda task: did.append(task.job.key)
    e.do_jobs()
    assert did == ["spider"]
    e.farmed = True
    did.clear(), e.do_jobs()
    assert len([d for d in did if d != "spider"]) == 2


def test_used_up_planter_is_looked_for_once(monkeypatch):
    g = FakeGame(lambda g: [])
    e, went = engine(g, bees=41), places(monkeypatch)
    e.cfg["planters"].update(on=True, slots=[MINE])
    g.slot_count, g.press_e, g.answer = lambda n: 0, lambda: False, lambda w: None
    e.do_jobs()
    assert [p for _, p in went] == ["Clover", "Dandelion"]
    went.clear()
    g.time += 3600
    e.do_jobs()
    assert not went and "5" in e.board.searched
    g.slot_count, g.time = lambda n: 1, g.time + 3600  # one came back: plant it again
    e.do_jobs()
    assert went and "5" not in e.board.searched


def test_a_planter_placed_by_hand_is_harvested_or_remembered(monkeypatch):
    for asks, planted in ((None, {}), ("still growing", {"5": "clover"})):
        g = FakeGame(lambda g: [])
        e, went = engine(g, bees=41), places(monkeypatch)
        e.cfg["planters"].update(on=True, slots=[MINE])
        g.slot_count, g.answer = lambda n: 0, lambda w, asks=asks: asks
        e.do_jobs()
        assert [p for _, p in went] == ["Clover"]
        assert {k: v["field"] for k, v in e.board.planted.items()} == planted


def test_says_where_it_goes_and_why():
    q = quest(State.ACTIVE, Objective("collect", "sunflower", False, 25_100_000, 57_000_000),
              Objective("kill", "spider", False, 3, 5), giver="brown", title="T")
    assert reason([q], "sunflower") == "Brown Bear needs 31.9M more pollen from here."
    g, seen = FakeGame(lambda g: [q]), []
    e = engine(g, bees=41)
    e.scene = seen.append
    e.cycle(None)
    trips = [s for s in seen if "title" not in s]
    assert len(trips) == 4 and all(s["seconds"] > 0 for s in trips)  # sent when a walk begins
    seen = [s for s in seen if "title" in s]
    assert [s["title"] for s in seen] == ["Spider: Spider", "Heading home", "Going to Sunflower",
                                          "Farming Sunflower", "Heading home"]
    assert seen[0]["why"] == "Brown Bear needs 2 more."
    assert seen[-1]["next"][-1][0] == "field" and seen[0]["quests"][0]["goals"][0]["need"] == 57_000_000


def test_the_field_you_picked_is_next_once():
    g = FakeGame(lambda g: [quest(State.ACTIVE, want("Clover"))])
    e = engine(g, bees=5)
    e.wish = "spider"
    play(e, 2)
    assert g.visits == ["spider", "clover"] and e.wish is None
    e.wish = "coconut"  # not unlocked, so it changes nothing
    assert e.next_field(None) == "clover"


def test_a_quest_handed_in_is_celebrated():
    g, seen = FakeGame(lambda g: [quest(State.COMPLETE, want("Clover", True), title="Old")]), []
    e = engine(g)
    e.scene = seen.append
    g.talk = lambda: setattr(g, "quests", lambda _: [quest(State.ACTIVE, want("Clover"), title="New")]) or True
    e.read_quests()
    for _ in range(3):
        e.visit_givers()
    assert [s["cheer"] for s in seen if "cheer" in s] == [{"giver": "black", "title": "Old"}]
