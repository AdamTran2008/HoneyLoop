"""Stats, saved choices, jobs, planters, interrupts and memory match."""
import numpy as np
import pytest

from honeyloop import config, stats, travel, vision
from honeyloop.jobs import HOUR, JOBS, Board
from honeyloop.memory import Memory
from honeyloop.questlog import giver_of, objective
from honeyloop.quests import GIVERS, Objective, State, next_field
from tests.test_engine import FakeGame, acct, engine, play, quest, want


# --- stats ---------------------------------------------------------------------------
def test_reads_the_real_menu_lines():
    lines = ["Movespeed: 28", "Bee Movespeed: 103%", "291% Convert Rate At Hive:",
             "3058% Convert Rate:", "YouHave41Bees", "You'veDiscovered39TypesofBees",
             "Critical Chance: 4%", "0% Super-Crit Chance:", "Bee Attack:"]
    got = stats.parse(lines)
    assert got == {"move_speed": 28, "bee_speed": 103, "convert_hive": 291, "convert": 3058,
                   "bees": 41, "types": 39, "crit": 4}


def test_impossible_values_are_ignored():
    assert stats.parse(["Movespeed: 2", "You Have 410 Bees"]) == {}


def test_a_change_needs_two_equal_readings():
    w = stats.Watch(move_speed=20.0)
    assert w.see("move_speed", 28) == "again" and w.values["move_speed"] == 20
    assert w.see("move_speed", 82) == "again" and w.values["move_speed"] == 20
    assert w.see("move_speed", 28) == "again"
    assert w.see("move_speed", 28) == "changed" and w.values["move_speed"] == 28
    assert w.see("move_speed", 28.2) == "same"


def test_engine_uses_new_stats_and_respects_manual():
    g = FakeGame(lambda g: [])
    e, told = engine(g), []
    e.tell = told.append
    e.cfg["auto"].update(move_speed=True, bees=True)
    e.measure()
    assert (e.account.move_speed, e.account.bees, g.speed) == (28.0, 41, 28.0)
    assert told[-1]["move_speed"] == 28.0
    e.cfg["auto"]["move_speed"] = False
    e.cfg["account"]["move_speed"] = 33.0
    e.use_stats()
    assert g.speed == 33.0 and e.account.bees == 41


def test_hive_number_changes_only_after_two_equal_walks():
    g, claimed = FakeGame(lambda g: []), []
    e = engine(g, hive_slot=4)
    e.claimed = claimed.append
    answers = iter([2, None, 2])
    g.measure_slot = lambda: next(answers)
    e.check_slot()
    assert claimed == [2] and e.account.hive_slot == 2
    e.check_slot = None


def test_hive_six_is_known_by_its_view():
    for saved, last, answers, slot in ((6, True, [], 6), (3, True, [None, 5], 6), (3, False, [5, 5], 5),
                                       (3, False, [6, 6, None, 6, 6], 3)):
        g = FakeGame(lambda g: [])
        e = engine(g, hive_slot=saved)
        walks = iter(answers)
        g.at_last_hive, g.measure_slot = lambda: last, lambda: next(walks)
        e.check_slot()
        assert e.account.hive_slot == slot and next(walks, "used up") == "used up"


def test_missing_the_hive_makes_it_check_the_number_again():
    g, claimed = FakeGame(lambda g: []), []
    e = engine(g, hive_slot=3)
    e.claimed = claimed.append
    g.find_hive = lambda: setattr(g, "home", e.account.hive_slot == 2) or g.home
    play(e, 3)
    assert claimed == [2] and e.respawns <= 3 + 1  # one miss, two walks to measure


def test_starting_away_from_our_own_hive_checks_its_number():
    g = FakeGame(lambda g: [])
    e = engine(g, hive_slot=3)
    g.home = False
    e.cycle = lambda current: (_ for _ in ()).throw(StopIteration)
    with pytest.raises(StopIteration):
        g.present = lambda: True
        e.run()
    assert e.account.hive_slot == 2


def test_bugs_our_bees_beat_to_it_count_as_killed():
    g = FakeGame(lambda g: [])
    e = engine(g)
    g.news = lambda image: "ladybug"
    assert e.kill(JOBS["ladybug"], "clover") == "killed"
    assert e.kill(JOBS["rhino"], "clover") == "not there"


def test_slot_from_measured_walks():
    assert vision.slot_from_tiles(41.50) == vision.slot_from_tiles(41.48) == 5  # measured in the game
    assert vision.slot_from_tiles(5) == 1 and vision.slot_from_tiles(50.7) == 6
    assert vision.slot_from_tiles(37) is None  # stuck on something else


# --- saved choices -------------------------------------------------------------------
def test_choices_survive_a_restart(tmp_path):
    file = tmp_path / "s.json"
    cfg = config.load(settings=None)
    cfg["jobs"]["on"] = ["clock"]
    cfg["planters"]["slots"] = [{"slot": 5, "kind": "Candy", "fields": ["Clover"]}]
    cfg["auto"]["bees"] = False
    config.save(cfg, file)
    again = config.load(settings=file)
    assert all(again[s] == cfg[s] for s in config.SECTIONS)


@pytest.mark.parametrize("text", ["", "{", "[]", '{"jobs": 3}', '{"jobs": {"on": 7, "new": 1}}'])
def test_a_broken_settings_file_falls_back_to_defaults(tmp_path, text):
    file = tmp_path / "s.json"
    file.write_text(text)
    assert config.load(settings=file) == config.load(settings=None)


def test_setups_keep_choices_but_not_old_stats(tmp_path):
    cfg = config.load(settings=None)
    cfg["jobs"]["on"], cfg["account"]["bees"] = ["mondo"], 10
    assert config.save_setup(cfg, " Night/run ", tmp_path) == "Nightrun"
    now = config.load(settings=None)
    now["account"]["bees"] = 41
    loaded = config.load_setup(now, "Nightrun", tmp_path)
    assert loaded["jobs"]["on"] == ["mondo"] and loaded["account"]["bees"] == 41
    assert config.setups(tmp_path) == ["Nightrun"]
    config.delete_setup("Nightrun", tmp_path)
    assert config.setups(tmp_path) == []
    with pytest.raises(ValueError):
        config.save_setup(cfg, "../", tmp_path)


# --- quests --------------------------------------------------------------------------
def test_kill_objectives_and_new_givers():
    assert objective("Defeat 5 Ladybugs. 2/5") == Objective("kill", "ladybug", False)
    assert objective("Defeat 3 Rhino Beetles. Complete!") == Objective("kill", "rhino", True)
    assert objective("Defeat 2 Werewolves. 0/2").target == "werewolf"
    assert objective("Defeat 100 Ants. 0/100") == Objective("kill", "ants", False)
    assert giver_of("Treat Tutorial") == "mother" and giver_of("Biology Study") == "science"
    assert giver_of("Rhino Rumble") == "panda" and set(GIVERS) >= {"mother", "science", "riley"}


def test_the_first_giver_in_the_list_decides():
    a = quest(State.ACTIVE, want("Clover"), giver="brown")
    b = quest(State.ACTIVE, want("Sunflower"), want("Dandelion"), giver="black")
    assert next_field([a, b], acct(), order=["brown", "black"]) == "clover"
    assert next_field([a, b], acct(), order=["black", "brown"]) != "clover"


# --- jobs ----------------------------------------------------------------------------
class Clock:
    def __init__(self, t=100 * HOUR): self.t = t
    def __call__(self): return self.t


def board(file=None, on=(), interrupt=(), **sections):
    cfg, clock = config.load(settings=None), Clock()
    cfg["jobs"].update(on=list(on), interrupt=list(interrupt))
    for name, values in sections.items():
        cfg[name].update(values)
    return Board(cfg, file, clock), clock


def names(tasks):
    return [t.job.key for t in tasks]


def test_every_job_has_routes_for_its_stops():
    for job in JOBS.values():
        for kind, place in job.stops:
            assert travel.plan(kind, place, acct(50))


def test_only_what_is_switched_on_ready_and_reachable():
    b, clock = board(on=["clock", "scorpion", "mm_extreme"])
    assert names(b.due(acct(10))) == ["clock"]
    assert names(b.due(acct(50))) == ["scorpion", "clock", "mm_extreme"] or \
        set(names(b.due(acct(50)))) == {"clock", "scorpion", "mm_extreme"}
    b.stamp(JOBS["clock"])
    assert "clock" not in names(b.due(acct(50)))
    clock.t += HOUR
    assert "clock" in names(b.due(acct(50)))


def test_bugs_have_a_timer_for_each_field():
    b, clock = board(on=["ladybug"])
    b.stamp(JOBS["ladybug"], "clover")
    assert [s[1] for s in b.due(acct(10))[0].stops] == ["strawberry", "mushroom"]
    clock.t += 301
    assert len(b.due(acct(10))[0].stops) == 3


def test_quest_kills_come_first_even_when_switched_off():
    q = quest(State.ACTIVE, Objective("kill", "rhino"), Objective("kill", "spider", True))
    b, _ = board(on=["clock"])
    assert names(b.due(acct(10), [q])) == ["rhino", "clock"]
    b.cfg["quests"]["kill"] = False
    assert names(b.due(acct(10), [q])) == ["clock"]


def test_night_and_top_of_the_hour():
    b, clock = board(on=["vicious", "mondo"])
    assert names(b.due(acct(41), night=False)) == ["mondo"]
    clock.t += 1800
    assert names(b.due(acct(41), night=True)) == ["vicious"]


def test_failures_are_retried_soon_but_not_forever():
    b, clock = board(on=["clock"])
    for _ in range(2):
        b.stamp(JOBS["clock"], ok=False)
        assert not b.due(acct())
        clock.t += 601
        assert b.due(acct())
    b.stamp(JOBS["clock"], ok=False)
    clock.t += 601
    assert not b.due(acct())


def test_timers_survive_a_restart(tmp_path):
    b, _ = board(tmp_path / "state.json", on=["clock"])
    b.stamp(JOBS["clock"])
    assert not board(tmp_path / "state.json", on=["clock"])[0].due(acct())
    (tmp_path / "state.json").write_text("{broken")
    assert board(tmp_path / "state.json", on=["clock"])[0].due(acct())


def test_planters_take_turns_and_never_share_a_field():
    slots = [{"slot": 5, "kind": "Candy", "fields": ["Clover", "Dandelion"]},
             {"slot": 4, "kind": "Plastic", "fields": ["Clover"]}]
    b, clock = board(planters={"on": True, "slots": slots})
    first = b.due(acct())[0]
    assert first.stops == (("gtp", "clover"),)
    b.placed(first.slot, "clover")
    assert not b.due(acct())  # clover is taken, so the other planter waits
    clock.t += 4 * HOUR
    assert names(b.due(acct())) == ["harvest"]
    b.harvested(slots[0])
    assert b.due(acct())[0].stops == (("gtp", "dandelion"),)


# --- the routine ---------------------------------------------------------------------
def test_interrupts_gathering_walks_home_does_it_and_returns():
    g = FakeGame(lambda g: [], fill=0.05)
    e = engine(g)
    e.board.cfg["jobs"].update(on=["clock"], interrupt=["clock"])
    e.board.stamp(JOBS["clock"])
    pressed = []
    g.press_e = lambda *words: pressed.append(g.time) or True
    field = e.cycle(None)
    e.fails.clear()
    while not pressed and g.time < 3 * HOUR:
        field = e.cycle(field)
    assert HOUR <= pressed[0] < HOUR + 200 and g.lost_pollen == 0


def test_without_interrupt_it_waits_for_the_trip_home():
    g = FakeGame(lambda g: [], fill=0.05)
    e = engine(g)
    e.board.cfg["jobs"].update(on=["clock"])
    e.board.stamp(JOBS["clock"])
    seen = []
    e.farm, farm = (lambda *a: seen.append(farm(*a)) or seen[-1]), e.farm
    play(e, 6)
    assert "interrupt" not in seen


def test_fight_ends_when_the_health_bars_are_gone():
    g = FakeGame(lambda g: [])
    e = engine(g)
    start = g.time
    g.monsters = lambda image: [(1, 1, .5)] if g.time < start + 20 else []
    assert e.kill(JOBS["spider"], "spider") == "killed" and g.time > start + 20
    g.monsters = lambda image: []
    assert e.kill(JOBS["spider"], "spider") == "not there"
    g.monsters = lambda image: [(1, 1, .5)]
    assert e.kill(JOBS["spider"], "spider") == "took too long"


def test_sprinklers_go_down_once_per_field():
    g = FakeGame(lambda g: [])
    g.sprinkle, put = (lambda kind, slot: put.append(kind)), []
    e = engine(g)
    e.cfg["sprinkler"]["kind"] = "silver"
    e.farm("sunflower", 1), e.farm("sunflower", 1), e.farm("clover", 1)
    assert put == ["silver", "silver"]


# --- pictures ------------------------------------------------------------------------
def test_health_bar_and_night():
    img = np.full((1009, 1920, 3), (60, 155, 50), np.uint8)
    assert vision.night(img) is False and vision.health_bars(img) == []
    img[400:408, 700:760], img[400:408, 760:800] = (68, 231, 31), (26, 19, 107)
    (x, y, left), = vision.health_bars(img)
    assert abs(x - 750) < 2 and abs(left - 0.6) < 0.02
    assert vision.night(np.full((1009, 1920, 3), (31, 72, 23), np.uint8)) is True
    assert vision.night(np.full((1009, 1920, 3), 200, np.uint8)) is None


@pytest.mark.parametrize("seed", range(5))
def test_memory_match_finds_every_pair_without_wasting_turns(seed):
    cards = np.random.default_rng(seed).permutation([i // 2 for i in range(16)])
    m = Memory(16)
    while (i := m.choose()) is not None:
        m.show(i, np.full((4, 4, 3), cards[i] * 25, np.uint8))
    assert m.pairs == 8 and m.turns <= 15


def test_a_countdown_on_the_prompt_sets_the_timer():
    assert stats.countdown("Use the Wealth Clock (22:41)") == 22 * 60 + 41
    assert stats.countdown("Memory Match (1:05:09)") == 3909
    assert stats.countdown("Use the Wealth Clock") is None
    g = FakeGame(lambda g: [])
    e = engine(g)
    e.board.cfg["jobs"]["on"] = ["clock"]
    g.press_e, e.farmed = lambda *words: 1361, True
    e.do_jobs()
    assert 1200 < e.board.ready_in(JOBS["clock"]) < 1362


def test_a_dispenser_that_gives_nothing_because_we_have_enough_waits():
    from honeyloop.game import Game
    g = Game.__new__(Game)
    g.frame, g.tap = lambda: None, lambda key: 1 / 0
    g.banner = lambda image: "You Already Have 10 or More Ant Passes"
    assert g.press_e("pass") == "enough"
    g = FakeGame(lambda g: [])
    e = engine(g)
    e.board.cfg["jobs"]["on"] = ["antpass"]
    g.press_e, e.farmed = lambda *words: "enough", True
    e.do_jobs()
    assert e.board.ready_in(JOBS["antpass"]) > 3 * 3600


def test_bugs_that_return_quickly_cannot_stop_us_from_gathering():
    g = FakeGame(lambda g: [])
    e = engine(g, bees=10)
    e.cfg["jobs"]["on"] = ["ladybug", "rhino"]
    e.kill = lambda *a: setattr(g, "time", g.time + 400) or "killed"  # slower than they return
    play(e, 2)
    assert len(g.visits) == 2


def test_what_may_interrupt_goes_before_quest_kills():
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    e.cfg["jobs"].update(on=["rhino", "clock"], interrupt=["clock"])
    assert [t.job.key for t in e.board.due(e.account)] == ["clock", "rhino"]


def fight(boss, news):
    """The result of going to Mondo Chick; `boss` and `news` give what shows after some seconds."""
    g = FakeGame(lambda g: [])
    e = engine(g, bees=41)
    start = []

    def at(show):
        start or start.append(g.time)
        return show(g.time - start[0])
    g.boss, g.news = lambda image: at(boss), lambda image: at(news)
    return e.kill(JOBS["mondo"], "mountaintop")


def test_a_boss_is_killed_only_when_the_game_says_so():
    bar = (900, 300, 0.4)
    assert fight(lambda t: bar if t < 20 else None, lambda t: "") == \
        "lost sight of it, it had 40% health left"
    assert fight(lambda t: bar if t < 20 or 30 < t < 60 else None,  # out of sight for a while
                 lambda t: "mondochick" if t > 60 else "") == "killed"
    assert fight(lambda t: bar if t < 20 else None,
                 lambda t: "mondochick" if t > 20 else "") == "killed"
    assert fight(lambda t: bar if t < 5 else None,
                 lambda t: "youdied" if t > 5 else "") == "died, it had 40% health left"
