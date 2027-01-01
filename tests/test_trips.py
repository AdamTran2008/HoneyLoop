"""Hive start, routes from your stats, boosters by quest, planters that are used up."""
import pytest

import numpy as np

from honeyloop import travel
from honeyloop.jobs import BOOSTS, JOBS, Task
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
    assert ("gtf", "pineapple") in e.avoid and "pineapple" not in e.blocked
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
    g.slot_count, g.press_e, g.answer = lambda n: 0, lambda *words: False, lambda w: None
    e.do_jobs()
    assert not went  # farming comes first
    e.farmed = True
    for _ in range(3):  # one field on each trip home
        e.do_jobs()
    assert [p for _, p in went] == ["Clover", "Dandelion"]
    assert not e.board.due(e.account, interrupting=True)
    went.clear()
    g.time += 3600
    e.do_jobs()
    assert not went and "5" in e.board.searched
    g.slot_count, g.time = lambda n: 1, g.time + 3600  # one came back: plant it again
    e.trip = e.clock()
    e.do_jobs()
    assert went and "5" not in e.board.searched


def test_a_planter_placed_by_hand_is_harvested_or_remembered(monkeypatch):
    for asks, planted in ((None, {}), ("still growing", {"5": "clover"})):
        g = FakeGame(lambda g: [])
        e, went = engine(g, bees=41), places(monkeypatch)
        e.cfg["planters"].update(on=True, slots=[MINE])
        g.slot_count, g.answer = lambda n: 0, lambda w, asks=asks: asks
        e.farmed = True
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
    g.talk = lambda name=None: setattr(g, "quests", lambda _: [quest(State.ACTIVE, want("Clover"), title="New")]) or True
    e.read_quests()
    for _ in range(3):
        e.visit_givers()
    assert [s["cheer"] for s in seen if "cheer" in s] == [{"giver": "black", "title": "Old"}]


def test_feels_around_for_a_prompt_that_the_route_missed():
    from honeyloop.game import Game
    g, at = Game.__new__(Game), {"w": 0, "a": 0, "d": 0}
    held = []
    g.down, g.up, g.wait = held.append, held.remove, lambda s: None

    def travel(tiles):
        for k in held:
            at[k] += tiles
    g.travel = travel
    g.prompt_text = lambda: "e use the thing"
    g.has_prompt = lambda: at["d"] - at["a"] == 2
    assert g.seek("use") and g.sought.endswith("2 right") and not held
    g.has_prompt = lambda: False
    assert not g.seek("use") and not held


def test_a_sunflower_line_read_with_a_stray_letter():
    from honeyloop.questlog import objective
    o = objective("Collect57,000.000Pollenf fromthe SunflowerField. 25,100,000/57,000,000")
    assert (o.action, o.target, o.need) == ("collect", "sunflower", 57_000_000)


def test_walks_right_until_the_ramp_stops_us(monkeypatch):
    """The picture moves until 41.5 tiles; a neighbour's bees stop it for a moment at 20."""
    from types import SimpleNamespace
    from honeyloop import game
    clock = [0.0]
    monkeypatch.setattr(game.time, "perf_counter", lambda: clock[0])
    g = game.Game.__new__(game.Game)
    g.paused = SimpleNamespace(is_set=lambda: False)
    g.ctl = SimpleNamespace(repeat=lambda: None)
    g.pace, g.tap = lambda: 28.0, lambda k: None

    def frame():
        clock[0] += 0.07
        at = min(41.5, clock[0] * 7)
        shade = 100 if at == 41.5 or 20 <= at < 21 else 100 + 40 * (int(clock[0] / 0.07) % 2)
        return np.full((1009, 1920, 3), shade, np.uint8)
    g.frame = frame
    assert abs(g.to_ramp() - 41.5) < 1.5


def test_opens_the_glider_in_an_instant():
    import time
    from types import SimpleNamespace
    from honeyloop import travel
    from honeyloop.game import Game
    g, log = Game.__new__(Game), []
    g.ctl = SimpleNamespace(held={"w"})
    g.check = lambda: None

    def hold(keys):
        g.ctl.held = set(keys)
        log.append((time.perf_counter(), "space" in keys))
    g.ctl.hold = hold
    travel.follow([["tap", "space", 2]], None, g)
    assert [down for _, down in log] == [True, False, True, False] and g.ctl.held == {"w"}
    assert log[2][0] - log[0][0] < 0.05


def test_harvests_its_own_planter_when_it_comes_by():
    g = FakeGame(lambda g: [])
    e, pressed = engine(g, bees=41), []
    e.cfg["planters"].update(on=True, slots=[{"slot": 4, "kind": "Plastic", "fields": ["Clover"]}])
    g.press_e = lambda *words, seek=True: pressed.append(1) or True
    g.answer = lambda w: None
    e.pass_planter("candy", "pinetree")  # not one of ours in the list
    assert not pressed
    e.pass_planter("plastic", "pinetree")
    assert pressed and not e.board.planted and e.done == {"Harvest planter": 1}
    g.answer = lambda w: "still growing"
    e.pass_planter("plastic", "pinetree")
    assert e.board.planted["4"]["field"] == "pinetree"


def test_spirit_bear():
    from honeyloop.questlog import STORY, giver_of
    assert giver_of("Spirit's Starter") == giver_of("The Wind And Its Ways") == "spirit"
    for giver, titles in STORY.items():  # no title may be taken for another bear's
        assert all(giver_of(t) == giver for t in titles if giver == "spirit")
    assert giver_of("Spirit of Springtime") == "black"
    few, enough = (travel.Account(n, 2, 28.0, False) for n in (34, 35))
    with pytest.raises(travel.RouteError):
        travel.plan("gtq", "spirit", few)
    there = travel.plan("gtc", "extrememm", enough)
    assert travel.plan("gtq", "spirit", enough)[:len(there)] == there


def test_only_presses_e_when_the_prompt_names_her(monkeypatch):
    from honeyloop.game import Game
    g, pressed = Game.__new__(Game), []
    says = ["play extreme memory match"]
    g.has_prompt, g.prompt_text = lambda: True, lambda: says[0]
    g.tap, g.down, g.up = pressed.append, lambda k: None, lambda k: None
    g.travel = g.wait = lambda n: None
    assert g.talk("spirit") is False and not pressed
    says[0] = "talk to spirit bear"
    g.frame = lambda: np.zeros((1008, 1920, 3), np.uint8)
    shown = [(5, 5)]  # the conversation opens, and one look later it is over
    monkeypatch.setattr("honeyloop.game.vision.find", lambda *a: shown.pop() if shown else None)
    assert g.talk("spirit") and pressed == ["e"]


def test_never_sends_a_trade_request():
    from honeyloop.game import Game
    g = Game.__new__(Game)
    g.has_prompt = lambda: True
    for text, ok in (("e trade with redfieldbooster", False), ("e use the red field booster", True), ("", False),
                     ("e request a trade", False), ("e talk to polar bear", False)):
        g.prompt_text = lambda text=text: text
        assert g.prompts("field", "booster") is ok, text
    g.has_prompt = lambda: False
    assert not g.prompts("booster")


def test_cancels_a_trade_and_never_accepts(monkeypatch):
    from types import SimpleNamespace
    from honeyloop.game import Game
    g, clicks = Game.__new__(Game), []
    g.frame, g.wait = lambda: np.zeros((1009, 1920, 3), np.uint8), lambda s: None
    g.mouse = lambda x, y, click=False: clicks.append((x, y))

    def box(x, y):
        return [[x, y], [x + 80, y], [x + 80, y + 20], [x, y + 20]]
    shown = [(box(260, 20), "Trading...", 1), (box(300, 220), "Accept", 1), (box(300, 260), "Cancel", 1)]
    monkeypatch.setattr(Game, "reader", SimpleNamespace(ocr=lambda image: (shown, 0)))
    assert g.leave_trade() and clicks == [(680 + 340, 184 + 270)]
    shown[:] = [(box(300, 260), "Cancel", 1)]  # some other question
    assert not g.leave_trade() and len(clicks) == 1


def test_farms_where_it_just_fought():
    g = FakeGame(lambda g: [quest(State.ACTIVE, want("Pine Tree"), Objective("kill", "mantis", False, 0, 5))])
    e = engine(g, bees=41)
    e.kill = lambda *a: "killed"
    walks = []
    e.go = lambda kind, place: walks.append((kind, place)) and False
    e.read_quests()
    assert e.do_jobs() == "pinetree" and walks == [("gtf", "pinetree")]  # not to Pineapple, not home


def test_errands_dont_eat_the_farming_time():
    g = FakeGame(lambda g: [])
    e, did = engine(g, bees=41), []
    e.cfg["jobs"].update(on=["spider", "ladybug", "rhino", "clock", "strawberry"], interrupt=[])
    e.farmed, now = True, [1000.0]
    e.clock, e.trip = lambda: now[0], 1000.0

    def do(task):
        did.append(task.job.key)
        now[0] += 60
    e.do = do
    assert e.do_jobs() is None and len(did) == 2


def test_the_red_booster_is_reached_on_foot():
    a = travel.Account(41, 5, 28.0, True)
    assert travel.best("gtb", "red", a) == travel.plan("gtb", "red", travel.Account(41, 5, 28.0, False))


def test_a_line_found_in_pieces_is_read_from_left_to_right():
    from honeyloop.questlog import blocks, in_order, objective
    lines = in_order([("100,000,000 Pollen from the Pine", 60, 100, 114), ("Collect", 10, 102, 116),
                      ("Tree Forest. 5/100,000,000", 30, 118, 132)])
    b, = blocks(lines)
    assert objective(b.text).target == "pinetree"


def test_a_goal_without_readable_progress_is_not_a_title():
    from honeyloop.questlog import Line, Log
    log = Log()
    texts = ["Mark Mechanics", "Collect 500 Honey Tokens. Complete!", "Craft 28 Ingredients with the Blender.",
             "Collect 5 Pollen from the Mushroom Field. 0/5", "Bucko Bee: Clean-up", "Collect 9 Red Pollen. 0/9"]
    log.add([Line(t, 40 + 50 * i, 60 + 50 * i) for i, t in enumerate(texts)], 600)
    q, = log.result(["science"])
    assert q.state is State.ACTIVE and [o.target for o in q.objectives if o.action == "collect"] == ["mushroom"]


def test_goo_quests_use_gumdrops_in_the_right_field():
    from honeyloop.questlog import objective
    for text, target in (("Collect 4,000,000 Goo from the Bamboo Field. 1/4,000,000", "bamboo"),
                         ("Collect 5 Goo from Blue Flowers. 0/5", "blue"), ("Collect 6,000,000 Goo. 0/6", "any")):
        o = objective(text)
        assert (o.action, o.target, o.done) == ("goo", target, False)
    g = FakeGame(lambda g: [quest(State.ACTIVE, objective("Collect 4 Goo from the Bamboo Field. 1/4"))])
    e, tapped = engine(g, bees=41), []
    e.read_quests()
    assert e.next_field(None) != "bamboo"  # off unless you say where the gumdrops are
    e.cfg["quests"].update(goo=3, gumdrops=2)
    e.read_quests()
    assert e.next_field(None) == "bamboo" and "goo" in e.why("bamboo")
    g.tap = tapped.append
    for now in (0, 1, 6, 12, 18):
        e.drop_gum("clover", now), e.drop_gum("bamboo", now)
    assert tapped == ["3", "3"]


def test_uses_a_machine_because_a_quest_asks():
    wants = lambda text, done=False: Objective("other", text, done, 1, 5)
    g = FakeGame(lambda g: [quest(State.ACTIVE, wants("Use the Wealth Clock 5 Times."),
                                  wants("Use the Red Field Booster 5 Times.", True))])
    e = engine(g, bees=41)
    e.cfg["jobs"].update(on=[])
    e.cfg["planters"]["on"] = False
    e.read_quests()
    assert [t.job.key for t in e.board.due(e.account, e.quests)] == ["clock"]
    e.cfg["quests"]["jobs"] = False
    assert not e.board.due(e.account, e.quests)


def test_remembers_who_had_no_quest_after_a_restart():
    from honeyloop.quests import Quest
    g = FakeGame(lambda g: [Quest("black", State.MISSING)])
    e = engine(g, bees=41)
    e.read_quests()
    e.visit_givers()
    assert g.talks and "nothing:black" in e.board.done
    talks, again = g.talks, engine(g, bees=41)
    again.givers.blocked.clear()
    fresh = type(again)(g, again.cfg, board=e.board, clock=again.clock)
    fresh.read_quests()
    fresh.visit_givers()
    assert g.talks == talks


def test_measures_what_each_field_makes(tmp_path):
    from honeyloop.jobs import Board
    from honeyloop.questlog import honey
    assert honey(["Honey", "4,157,977,064", "(+414/sec)"]) == 4_157_977_064 and honey(["Honey", "???"]) is None
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    e.board = Board(e.cfg, file=tmp_path / "state.json", now=lambda: g.time)
    now = [5e6]
    g.honey = lambda: now[0]
    e.count_honey("pepper", 1e6, 240)
    assert round(e.board.rate("pepper")) == 1e6 and e.board.rate("rose") is None
    e.count_honey("pepper", 9e6, 240)  # honey was spent: not a measurement
    e.count_honey("pepper", None, 240)
    assert round(e.board.rate("pepper")) == 1e6
    for _ in range(100):  # the hive got twice as good
        now[0] = 1e9
        e.count_honey("pepper", 1e9 - 8e6, 240)
    assert 1.8e6 < e.board.rate("pepper") <= 2.01e6
    assert Board(e.cfg, file=tmp_path / "state.json").rate("pepper") == e.board.rate("pepper")


def test_does_not_keep_looking_for_a_quest_that_is_not_there():
    from honeyloop.quests import Quest
    asked = []
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    e.cfg["quests"]["givers"] = ["black", "mother"]
    e.board.done["nothing:mother"] = e.board.now()
    g.read_quests = lambda names: asked.append(list(names)) or [
        Quest(n, State.MISSING if n == "mother" else State.ACTIVE) for n in names]
    e.read_quests()  # the first time everybody: you may have taken one yourself
    e.read_quests()
    assert [q.giver for q in e.quests] == ["black", "mother"]
    g.time += e.givers.NOTHING + 1
    e.read_quests()
    assert asked == [["black", "mother"], ["black"], ["black", "mother"]]


def test_reads_the_field_from_the_messages_of_the_game():
    from honeyloop.questlog import fields_in
    got = fields_in(["+891 Honey (from Pine Tree Forest)", "+1 Treat (trom Pumpkin Patch)", "+950 Honey(trom Token Link)",
                     "+1.014 Honey (from Cactus Fietd)", "+3 Blueberries (from Festive Gift)", "+1 Bond (from Spider)",
                     "+5 Honey (from Mountain Top Field)", "+2 Honey (from Blue Flower Field)", "+9 Honey (from Blue Pulse)"])
    assert [f for _, f in got] == ["pinetree", "pumpkin", "cactus", "mountaintop", "blueflower"]


def test_one_message_from_the_neighbours_is_not_straying():
    from honeyloop.questlog import Referee
    r = Referee("pinetree")
    assert r.add([("a", "pumpkin")]) is None and r.add([("a", "pumpkin")]) is None  # still on the screen
    assert r.add([("b", "pinetree")]) is None and r.add([("c", "pumpkin")]) is None
    assert r.add([("d", "pumpkin")]) == "pumpkin"


def test_strayed_into_another_field_walks_home_from_there():
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    e.board.due = lambda *a, **k: []
    n, went, go = iter(range(999)), [], e.go
    e.go = lambda kind, place: went.append((kind, place)) or go(kind, place)
    g.field_messages = lambda image: [(str(next(n)), "pumpkin")]
    e.cycle("pinetree")
    assert ("wf", "pumpkin") in went and not g.lost_pollen


def test_a_glide_that_missed_is_walked_next_time(monkeypatch):
    from honeyloop import travel
    monkeypatch.setattr(travel, "SHAKY", set())
    e = engine(FakeGame(lambda g: []), bees=41)
    e.account = travel.Account(hive_slot=5, bees=41, move_speed=28, red_cannon=True)
    results = iter(["no prompt", "used"])
    e.press = lambda *a: next(results)
    routes, follow = [], travel.follow
    travel.follow = lambda steps, *a: routes.append(travel.duration(steps, e.account))
    try:
        for _ in range(2):
            e.do(Task(JOBS["strawberry"], JOBS["strawberry"].stops))
    finally:
        travel.follow = follow
    assert ("gtc", "strawberrydis") in e.avoid and routes[1] > 2 * routes[0]


def test_gives_up_when_it_cannot_climb_back():
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    e.board.due = lambda *a, **k: []
    ticks = iter(range(10 ** 6))
    # On the ledge some pollen still comes in now and then, so it never looks quite idle.
    g.pollen_changed = lambda: next(ticks) % 24 == 0 if g.time > 40 else True
    began = g.time
    assert e.farm("pepper", 60) == "drifted" and g.time - began < 200


def test_walks_to_the_middle_before_walking_home():
    from honeyloop.policy import Gatherer
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    e.gatherer = Gatherer(e.cfg["gather"], {})
    e.gatherer.pos = (30.0, -20.0)
    held, g.bag = [], 50
    g.hold = held.append
    g.frame = lambda: setattr(g, "time", g.time + 0.1) or np.zeros((360, 640, 3), np.uint8)
    e.centre()
    assert held[0] == ("s", "a") or set(held[0]) == {"a", "s"}
    x, y = e.gatherer.pos
    assert x * x + y * y < 16 and held[-1] == ()


def test_event_machines_are_used_and_their_loot_picked_up():
    g = FakeGame(lambda g: [])
    g.wait = lambda s: None
    e = engine(g, bees=41)
    e.account = acct(41)
    picked = []
    e.collect = picked.append
    for key in ("stockings", "feast", "gingerbread", "snowmachine", "candles", "samovar", "lidart"):
        job = JOBS[key]
        assert e.loot(job, job.stops[0][1]) == "used"
        assert travel.best(*job.stops[0], e.account)
    assert len(picked) == 7
    g.press_e = lambda *a, **k: False  # not unlocked yet
    assert e.loot(JOBS["samovar"], "samovar") == "no prompt" and len(picked) == 7


def test_a_goal_that_was_not_read_is_not_finished():
    from honeyloop.quests import with_forgotten
    kill, sun = Objective("kill", "mantis", True), Objective("collect", "sunflower", False, 27, 60)
    before = quest(State.ACTIVE, kill, sun, giver="polar", title="Pumpkin Pie")
    half = quest(State.COMPLETE, kill, giver="polar", title="PumpkinPie")
    q = with_forgotten(half, before)
    assert q.state is State.ACTIVE and sun in q.objectives
    done = quest(State.COMPLETE, kill, Objective("collect", "sunflower", True), giver="polar", title="Pumpkin Pie")
    assert with_forgotten(done, before) is done
    assert with_forgotten(half, None) is half
    other = quest(State.COMPLETE, kill, giver="polar", title="Trail Mix")  # a new quest
    assert with_forgotten(other, before) is other


def test_steps_back_on_the_pad_when_it_slid_off():
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    g.home, g.bag, back = False, 40, []
    g.wait = lambda s: setattr(g, "time", g.time + s)
    g.has_prompt = lambda: g.home
    g.on_pad = lambda: back.append(1) or setattr(g, "home", True) or True
    e.make_honey()
    assert g.bag == 0 and back == [1] and not g.lost_pollen and g.time < 20


def test_event_quests_are_told_from_the_normal_ones():
    from honeyloop.questlog import event_giver, giver_of
    titles = {"PolarBear'sBeesmasFeast": "polar", "MotherBear'sGingerbread House": "mother",
              "SpiritBear'sGalentine'sShrine": "spirit", "ScienceBear'sBeesmasLights": "science",
              "Honey Bee's Honey Hunt": None, "PolarBear:Pumpkin Pie": None, "TheBasicsofBeesmas": None,
              "Mark Mechanics": None}
    assert {t: event_giver(t) for t in titles} == titles
    assert giver_of("PolarBear'sBeesmasFeast") == "other"  # so it isn't taken for the normal quest


def test_hands_in_event_quests_and_greets_once_a_day():
    g = FakeGame(lambda g: [quest(State.ACTIVE, want("rose"))])
    e = engine(g, bees=41)
    e.account = acct(41)
    e.cfg["quests"].update(event=True, givers=["black", "polar"])
    went, e.go = [], lambda kind, place: went.append(place)
    for _ in range(4):
        e.trip = e.clock()
        e.visit_for_event()
    assert went == ["black", "polar"] and g.talks == 2
    g.event_quests = [quest(State.COMPLETE, want("rose", True), giver="polar", title="PolarBear'sBeesmasFeast")]
    e.read_quests()
    e.visit_for_event()
    assert len(went) == 2  # one reading can be wrong
    e.read_quests()
    for _ in range(3):
        e.trip = e.clock()
        e.visit_for_event()
    assert went == ["black", "polar", "polar"]


def test_a_locked_machine_is_left_alone_for_long():
    g = FakeGame(lambda g: [])
    g.locked = lambda: True
    e = engine(g, bees=41)
    e.account, job = acct(41), JOBS["stockings"]
    e.press = lambda *a: 1 / 0
    e.do(Task(job, job.stops))
    assert e.board.ready_in(job) > 11 * 3600 and not e.avoid


def test_a_missed_greeting_is_tried_again_in_an_hour_and_nobody_is_greeted_twice():
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    e.account = acct(41)
    e.cfg["quests"].update(event=True, givers=["black", "mother"])
    e.quests = [quest(State.MISSING, giver="mother")]
    now, went = [1e6], []
    e.board.now, e.go = (lambda: now[0]), lambda kind, place: went.append(place)
    g.talk = lambda giver: False
    for _ in range(3):
        e.trip = e.clock()
        e.visit_for_event()
    assert went == ["black"]  # Mother Bear gets a normal visit
    now[0] += 3700
    g.talk = lambda giver: True
    for _ in range(3):
        e.trip = e.clock()
        e.visit_for_event()
    assert went == ["black", "black"]
    now[0] += 3700
    e.visit_for_event()
    assert went == ["black", "black"]


def test_walking_past_the_red_cannon_is_put_right_by_stepping_back(monkeypatch):
    from honeyloop import game
    g, at, now, held = game.Game.__new__(game.Game), [0.0], [0.0], set()
    monkeypatch.setattr(game.time, "perf_counter", lambda: now[0])
    g.down, g.up, g.tap = held.add, held.discard, lambda k: None

    def wait(seconds):
        now[0] += seconds
        at[0] = min(100, at[0] + 40 * seconds * (("d" in held) - ("a" in held)))
    g.wait = wait

    def prompt(name):  # one look takes long enough to run past
        wait(1.0 if "d" in held else 0.05)
        return 55 < at[0] < 65 and "d" not in held
    g.prompt = prompt
    assert g.find_cannon() and 55 < at[0] < 65 and not held


def test_an_open_conversation_is_ended_before_anything_else(monkeypatch):
    import numpy as np
    from honeyloop import game
    g, left, done = game.Game.__new__(game.Game), [3], []
    g.frame = lambda: np.zeros((900, 1600, 3), np.uint8)
    monkeypatch.setattr(game.vision, "find", lambda *a: (5, 5) if left[0] else None)
    g.mouse = lambda *a, **k: left.__setitem__(0, left[0] - 1)
    g.wait, g.release, g.menu = lambda s: None, lambda: None, lambda *a: None
    g.tap = lambda key: done.append((key, left[0]))
    g.face_hives = g.at_hive = lambda: True
    assert g.respawn() and done == [("esc", 0), ("r", 0), ("enter", 0)]


def test_any_pollen_never_decides_the_field_while_another_goal_names_one():
    from honeyloop.quests import field_work, next_field
    quests = [quest(State.ACTIVE, want("any"), want("stump"))]
    assert dict(field_work(quests, acct(41))) == {"stump": 1}
    assert next_field(quests, acct(41), current="blueflower") == "stump"


def goal(field, have, need):
    return Objective("collect", field, False, have, need)


def test_nearly_done_goals_first_and_hopeless_ones_last():
    from honeyloop.quests import next_field
    black = quest(State.ACTIVE, goal("any", 0, 5e8), goal("stump", 4e6, 3e8))
    brown = quest(State.ACTIVE, goal("dandelion", 23e6, 57e6), giver="brown")
    polar = quest(State.ACTIVE, goal("sunflower", 53_000, 60_000), giver="polar")
    pace, order = {"stump": 2e5, "strawberry": 2.9e6, "pinetree": 1.5e6}, ["black", "brown", "polar"]

    def pick(quests, current=None, pace=pace):
        return next_field(quests, acct(41), current, order=order, pace=pace)
    assert pick([black, brown, polar], "stump") == "sunflower"  # seconds of work
    assert pick([black, brown], "stump") == "dandelion"  # not measured, but under 4 hours
    spirit = quest(State.ACTIVE, goal("stump", 3e6, 2e7), giver="spirit")
    assert pick([black, brown, spirit]) == "dandelion"  # 85 minutes for Spirit Bear, but Brown comes first
    assert pick([black, spirit]) == "stump"
    assert pick([black], "stump") == "stump"  # nothing better to do
    assert pick([black, brown, polar], pace={}) == "stump"  # nothing measured: the order decides


def test_a_field_known_to_be_good_beats_an_unknown_one():
    from honeyloop.quests import next_field
    brown = quest(State.ACTIVE, goal("blue", 81e6, 1e8), giver="brown")
    pace = {"stump": 2e5, "sunflower": 9e5, "pinetree": 1.8e6, "pepper": 3.7e6, "strawberry": 2.8e6, "rose": 2.3e6}
    assert next_field([brown], acct(41), pace=pace) == "pinetree"  # not Bamboo, as it once did


def test_learns_how_fast_a_field_gives_pollen():
    e = engine(FakeGame(lambda g: []), bees=41)
    before = [quest(State.ACTIVE, goal("stump", 4e6, 3e8))]
    e.quests = [quest(State.ACTIVE, goal("stump", 4.8e6, 3e8))]
    e.count_pollen("stump", before, 240)
    e.count_pollen("rose", before, 240)
    assert e.board.pace() == {"stump": 2e5}


def test_dying_twice_in_a_field_gives_it_a_rest():
    e = engine(FakeGame(lambda g: []), bees=41)
    now = [1000.0]
    e.clock = lambda: now[0]
    assert not e.give_rest("stump")
    now[0] += 300
    assert e.give_rest("stump") and "stump" in e.blocked
    now[0] += 600
    assert not e.give_rest("rose") and "rose" not in e.blocked


def test_farming_ends_when_the_game_says_we_died():
    g = FakeGame(lambda g: [quest(State.ACTIVE, want("stump"))], dead_fields=("stump",))
    g.news = lambda image: "youdied"
    e = engine(g, bees=41)
    e.account = acct(41)
    g.field = "stump"
    e.read_quests()
    start = e.clock()
    assert e.farm("stump", 10) == "died" and e.clock() - start < 10


def test_after_dying_the_camera_is_put_right_again():
    g = FakeGame(lambda g: [])
    turned = []
    g.home, g.face_hives = True, lambda: turned.append(1) or True
    e = engine(g, bees=41)
    e.after_dying()
    assert turned and e.respawns == 0
    g.face_hives = lambda: False
    e.after_dying()
    assert e.respawns == 1


def test_time_beside_a_field_says_nothing_about_it():
    g = FakeGame(lambda g: [])
    g.honey = lambda: 2e6
    e = engine(g, bees=41)
    e.stayed = False
    e.count_honey("dandelion", 1e6, 200)
    assert e.board.pace() == {}
    e.stayed = True
    e.count_honey("dandelion", 1e6, 200)
    assert e.board.pace()["dandelion"] == 3e5


def test_dying_after_a_kill_is_reported_as_such():
    g = FakeGame(lambda g: [])
    g.monsters = lambda image: [(1, 1, 1.0)]
    g.news = lambda image: "mantis youdied"
    e = engine(g, bees=41)
    assert e.kill(JOBS["mantis"], "pinetree") == "died after defeating one"


def test_a_goal_of_which_the_number_was_not_read_keeps_what_was_known():
    from honeyloop.quests import with_forgotten
    before = quest(State.ACTIVE, goal("dandelion", 30e6, 57e6), giver="brown")
    now = quest(State.ACTIVE, Objective("other", "Collect 57,000,000 Pollen from the Dandelion Field", False), giver="brown")
    assert "dandelion" in [o.target for o in with_forgotten(now, before).objectives]


def test_the_field_messages_also_tell_that_we_died():
    import numpy as np
    from honeyloop.game import Game
    from honeyloop.questlog import Line
    g, texts = Game.__new__(Game), [["+2 Honey (from Stump Field)"], ["You died! Your bees must recover at the hive."], []]

    class Done:
        def __init__(self, lines): self.lines = lines
        def done(self): return True
        def result(self): return [Line(t, 0, 9) for t in self.lines]
    g._reader = type("R", (), {"later": lambda self, image: Done(texts.pop(0) if texts else [])})()
    g._field_read, g._field_at, image, seen = None, 0.0, np.zeros((900, 1600, 3), np.uint8), []
    for _ in range(4):
        g.field_messages(image)
        seen.append(g.died)
    assert seen == [False, False, True, False]


def test_an_open_goal_can_not_just_disappear_from_an_active_quest():
    from honeyloop.quests import with_forgotten
    before = quest(State.ACTIVE, want("red"), want("pumpkin"), giver="brown")
    unread = quest(State.ACTIVE, want("pumpkin"), giver="brown")
    finished = quest(State.ACTIVE, want("red", True), want("pumpkin"), giver="brown")
    assert [o.target for o in with_forgotten(unread, before).objectives] == ["pumpkin", "red"]
    assert with_forgotten(finished, before) == finished


def test_goes_round_the_fence_before_giving_up_a_full_backpack():
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    tries = []
    g.home, g.bag = False, 90.0

    def find_hive():
        tries.append(1)
        g.home = len(tries) == 2
        return g.home
    g.find_hive = find_hive
    e.go = lambda kind, place: None
    e.go_home("rose")
    assert len(tries) == 2 and e.respawns == 0 and g.bag == 90.0
    g.home, g.find_hive = False, lambda: False
    e.go_home("rose")
    assert e.respawns == 1  # the last resort


def test_the_way_home_from_rose_avoids_the_fence():
    from honeyloop import travel
    steps = travel.plan("wf", "rose", acct(41))
    assert steps[6] == ["walk", 6.7, ["a"]] and steps[10] == ["walk", 22, ["w"]]
    assert travel.plan("wf", "rose", acct(41)) == steps  # Natro's own data stays as it is


def test_looks_for_spirit_bear_behind_us_as_well():
    from honeyloop.game import Game
    g, at, held = Game.__new__(Game), {"x": 0, "y": 0}, []
    g.down, g.up, g.wait = held.append, held.remove, lambda s: None

    def travel(tiles):
        k = held[-1]
        at["x"] += tiles * ((k == "d") - (k == "a"))
        at["y"] += tiles * ((k == "w") - (k == "s"))
    g.travel = travel
    g.prompts = lambda *words: at["y"] <= -4 and at["x"] <= -1
    assert g.seek("spirit") and g.sought == "4 back, 1 left"
    at.update(x=0, y=0)
    g.prompts = lambda *words: at["y"] >= 3
    assert g.seek("panda") and at["x"] < 0  # everyone else: forwards, as before


def test_a_finished_quest_is_handed_in_after_a_full_backpack_too():
    state = {"polar": State.ACTIVE}
    g = FakeGame(lambda g: [quest(State.ACTIVE, want("pepper")),
                            quest(state["polar"], want("rose", state["polar"] is State.COMPLETE), giver="polar", title="P")])
    e = engine(g, bees=41)
    e.account = acct(41)
    e.cfg["quests"]["givers"] = ["black", "polar"]
    went = []
    e.go = lambda kind, place: went.append((kind, place))
    e.farm, e.centre = (lambda field, minutes: "full"), lambda: None
    current = e.cycle(None)
    assert current == "pepper" and ("gtq", "polar") not in went
    state["polar"] = State.COMPLETE
    e.read_quests()
    e.read_quests()  # one reading can be wrong
    e.cycle(current)
    assert ("gtq", "polar") in went


def test_one_mistake_in_the_program_does_not_end_the_night():
    import pytest
    g = FakeGame(lambda g: [])
    g.present = lambda: True
    e = engine(g, bees=41)
    said, cycles = [], []
    e.log = said.append
    e.measure = lambda everything=False: None
    e.check_slot = lambda: None
    e.hop_due = lambda: None

    def cycle(current):
        cycles.append(1)
        raise ValueError("cannot convert float NaN to integer")
    e.cycle = cycle
    with pytest.raises(ValueError):
        e.run()
    assert len(cycles) == 3 and sum("Mistake in HoneyLoop" in s for s in said) == 3 and e.respawns == 2


def test_steps_back_from_a_neighbouring_field_once(monkeypatch):
    import honeyloop.engine as engine_module
    looks = []
    monkeypatch.setattr(engine_module, "path_is_behind", lambda image: looks.append(1) or len(looks) == 5)
    g = FakeGame(lambda g: [quest(State.ACTIVE, want("pumpkin"))])
    g.field, held, n = "pumpkin", [], [0]
    g.hold = lambda keys: held.append(set(keys))
    g.travel = lambda tiles: held.append(tiles)

    def messages(image):
        n[0] += 1
        return [(f"{n[0]}honeyfromcactusfield", "cactus")]
    g.field_messages = messages
    e = engine(g, bees=41)
    said = []
    e.account, e.log = acct(41), said.append
    e.read_quests()
    assert e.farm("pumpkin", 10) == "strayed" and e.strayed == "cactus"  # the second time it goes home
    assert len(looks) == 5 and held[held.index(4) - 1] == {"w"} and held.count(4) == 1
    assert sum("stepping back into Pumpkin" in s for s in said) == 1


def test_goes_home_when_the_way_back_is_not_found(monkeypatch):
    import honeyloop.engine as engine_module
    monkeypatch.setattr(engine_module, "path_is_behind", lambda image: False)
    g = FakeGame(lambda g: [])
    held = []
    g.hold = lambda keys: held.append("".join(keys))
    g.travel = lambda tiles: None
    e = engine(g, bees=41)
    start = e.clock()
    assert not e.step_back("w") and e.clock() - start < 20
    assert held == ["w", "d", "w", "a", "w", "a", "w", ""]  # a planter can stand in the way


def test_the_reason_names_who_really_needs_the_field():
    from honeyloop.quests import reason
    quests = [quest(State.ACTIVE, goal("any", 0, 5e8)), quest(State.ACTIVE, goal("white", 1.1e8, 1.5e8), giver="spirit")]
    assert reason(quests, "pumpkin") == "Spirit Bear needs 40M more white pollen from here."
    assert reason(quests, "pepper").startswith("Black Bear needs 500M more")


def test_every_neighbouring_field_has_a_way_back():
    from honeyloop import travel
    for (ours, other), (key, tiles) in travel.BACK.items():
        assert {ours, other} <= set(travel.FIELD_BEES) and key in "wasd" and (tiles or key == "w")
    held = []
    g = FakeGame(lambda g: [])
    g.hold, g.travel = lambda keys: held.append("".join(keys)), held.append
    assert engine(g, bees=41).step_back("w", 14) and held == ["w", 14, ""]


def test_keeps_away_from_mountain_top_while_mondo_chick_is_there():
    e = engine(FakeGame(lambda g: []), bees=41)
    e.cfg["jobs"]["on"] = []
    hour = 500_000 * 3600
    for minute, away in ((30, 0), (55, 25), (0, 20), (11, 9), (21, 0)):
        e.blocked, e.resting = set(), {}
        e.board.now = lambda minute=minute: hour + minute * 60
        e.mind_mondo()
        assert ("mountaintop" in e.blocked) == bool(away)
        if away:
            assert abs(e.resting["mountaintop"] - e.clock() - away * 60) < 5
    e.blocked, e.wish = set(), "mountaintop"  # you picked it yourself
    e.board.now = lambda: hour
    e.mind_mondo()
    assert not e.blocked


def test_a_field_we_keep_falling_out_of_gets_a_rest():
    def runs(field, other):
        g = FakeGame(lambda g: [quest(State.ACTIVE, want(field))])
        e = engine(g, bees=41)
        e.account = acct(41)
        e.go = lambda kind, place: None

        def farm(place, minutes):
            e.strayed = other
            return "strayed"
        e.farm = farm
        return [e.cycle(field), e.cycle(field)], field in e.blocked
    assert runs("clover", "dandelion") == (["clover", None], True)
    assert runs("pumpkin", "cactus") == (["pumpkin", "pumpkin"], False)  # there we can step back


def test_the_way_home_from_dandelion_is_our_own():
    from honeyloop import travel
    steps = travel.plan("wf", "dandelion", acct(41))
    assert steps[1:3] == [["walk", 14, ["d"]], ["walk", 41, ["w", "d"]]]  # the way there, backwards
    steps[1][1] = 99
    assert travel.plan("wf", "Dandelion", acct(41))[1][1] == 14  # nobody can change it by accident
    assert travel.plan("gtf", "dandelion", acct(41))[2] == ["walk", 39.0, ["s", "a"]]


def test_presses_e_again_when_no_conversation_opens():
    from honeyloop.game import Game
    g, pressed, opens = Game.__new__(Game), [], [2]
    g.wait, g.tap, g.end_talk = lambda s: None, pressed.append, lambda: True
    g.prompts = lambda *words: True
    g.talking = lambda: len(pressed) >= opens[0]
    assert g.talk("polar") and pressed == ["e", "e"]
    pressed.clear()
    opens[0] = 99
    assert not g.talk("polar") and len(pressed) == 3  # so it is tried again in ten minutes, not in an hour


def test_looks_at_the_quests_sooner_when_a_goal_is_nearly_done():
    e = engine(FakeGame(lambda g: []), bees=41)
    e.board.pace = lambda: {"rose": 3e6}
    e.cfg["quests"].update(check_minutes=4, smart=True)
    now = [1000.0]
    e.clock = lambda: now[0]
    e.quests_at = 1000.0
    e.quests = [quest(State.ACTIVE, goal("rose", 0, 60_000), giver="polar")]
    now[0] += 45
    assert e.quests_due("rose") and not e.quests_due() and not e.quests_due("cactus")
    assert not e.quests_due("rose", since=1010.0)  # we only just came: a bug could be waiting
    e.quests = [quest(State.ACTIVE, goal("rose", 0, 3e7), giver="polar")]
    assert not e.quests_due("rose")


def test_notices_that_it_died_while_reading_the_quests():
    g = FakeGame(lambda g: [quest(State.ACTIVE, want("pumpkin"))])
    e = engine(g, bees=41)
    e.account = acct(41)
    e.read_quests()
    g.field = "pumpkin"
    read = e.read_quests

    def killed(names=None):
        read(names)
        g.home = True  # a Werewolf got us, and the message is gone by now
    e.read_quests = killed
    e.quests_at = e.clock() - 9999
    assert e.farm("pumpkin", 10) == "died"


def test_a_boost_that_is_nearly_over_no_longer_picks_the_field():
    e = engine(FakeGame(lambda g: []), bees=41)
    e.account = acct(41)
    e.quests = [quest(State.ACTIVE, want("pinetree"), want("blue"))]
    now = [1000.0]
    e.clock = lambda: now[0]
    e.boosted = ("blueflower", now[0] + 15 * 60)
    assert e.next_field(None) == "blueflower"
    now[0] += 11 * 60
    assert e.next_field(None) == "pinetree" and e.boosted is None
