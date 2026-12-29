from pathlib import Path

import cv2
import pytest

from honeyloop import ants
from honeyloop.ants import LANES, Arena

HERE = Path(__file__).parent


@pytest.mark.parametrize("name, lane", [("front", 0), ("middle", 1), ("back", 2), ("none", None)])
def test_red_doors_on_real_pictures(name, lane):
    image = cv2.imread(str(HERE / f"ant_door_{name}.jpg"))
    rows = ants.red_doors(image)
    if lane is None:
        assert rows == []
        return
    assert len(rows) == 1
    row, col = ants.own_place(image)
    assert abs(row - 1.9) < .3 and abs(col - 2.3) < 1.2 or lane == 2
    arena = Arena({}, row=row)
    arena.red(rows, 0)
    assert list(arena.danger) == [lane]


def walk(arena, seconds, start=0.0, tokens=(), dt=.1):
    now = start
    while now < start + seconds:
        arena.moved(arena.step(tokens, now), .7)
        now += dt
    return now


def test_leaves_the_lane_of_the_red_door_in_time_and_stays_out():
    for lane in range(3):
        arena = Arena({}, row=LANES[lane])
        arena.red([ants.DOORS[lane] - arena.row], 0)
        now = walk(arena, 1.0)
        assert arena.lane(arena.row) != lane
        while now < 4.9:
            arena.moved(arena.step([("coin", 1, 0, LANES[lane] - arena.row)], now), .7)
            assert arena.lane(arena.row) != lane
            now += .1


def test_two_lanes_blocked_leaves_the_third():
    arena = Arena({})
    arena.red([ants.DOORS[0] - arena.row, ants.DOORS[1] - arena.row], 0)
    walk(arena, 2)
    assert arena.lane(arena.row) == 2


def test_visits_fresh_flowers_and_stays_inside():
    arena, seen, now = Arena({}), set(), 0
    for _ in range(600):
        arena.moved(arena.step((), now), .7)
        now += .1
        assert abs(arena.col) <= 11 and 0 <= arena.row <= 11.5
        seen.add((arena.lane(arena.row), round(arena.col / 3)))
    assert len(seen) >= 10


def test_reads_the_board():
    assert ants.board(["Time:4:35", "Round:3", "6,122/8,000", "Score:13", "+112"]) == {
        "left": 275, "round": 3, "pollen": 6122, "goal": 8000, "score": 13}
    assert "round" not in ants.board(["Round:73", "6,122/8,000"])
    assert ants.board(["1,386,604/38,000"]) == {}
    assert ants.board(["Time:4:5u", "Rclnd:3", "8,739/16,"]) == {}


def test_keeps_away_from_ants_but_not_into_a_mower():
    arena = Arena({}, row=LANES[1])
    arena.goal = (LANES[1], 4)
    assert "d" not in arena.step((), 0, ants=[(2, 0)])
    arena.danger[0] = 99
    for _ in range(20):
        arena.moved(arena.step((), 1, ants=[(0, 1.5)]), .5)
        assert arena.lane(arena.row) != 0


def test_a_token_next_to_an_ant_is_left_alone():
    coin = [("coin", .9, 3, 0)]
    arena = Arena({"coin": 5}, row=LANES[1])
    assert arena.step(coin, 0) == ("d",)
    assert Arena({"coin": 5}, row=LANES[1], way=-1).step(coin, 9, ants=[(4, 0)]) != ("d",)


@pytest.mark.parametrize("text", ["Defeat 100 Ants. 12/100", "Defeat 20 Fire Ants. 0/20",
                                  "Collect 10.000.000Pollen from theAn Field.5/10.000,000",
                                  "Collect 10,000,000 Pollen from the Ant Field. 5/10,000,000"])
def test_ant_quests_are_played_only_when_allowed(text):
    from honeyloop.config import load
    from honeyloop.jobs import Board
    from honeyloop.questlog import objective
    from honeyloop.quests import Quest, State
    from honeyloop.travel import Account
    goal = objective(text)
    assert (goal.action, goal.target, goal.done) == ("kill", "ants", False)
    quests, cfg = [Quest("black", State.ACTIVE, "T", (goal,))], load(settings=None)
    keys = lambda: [t.job.key for t in Board(cfg, file=None).due(Account(10, 3, 20.0, False), quests)]
    assert "ants" not in keys()  # passes are not spent unasked
    cfg["quests"]["ants"] = True
    assert "ants" in keys()


def test_mantises_are_not_ants():
    from honeyloop.questlog import objective
    assert objective("Defeat 5 Mantises. 0/5").target == "mantis"


def test_waits_for_the_dispenser_message_before_entering():
    class Game:
        said, held = [3000, 2999, True], []
        def press_e(self): return self.said.pop(0)
        def wait(self, s): pass
        def hold(self, keys): self.held.append(keys)
        def travel(self, tiles): pass
        def release(self): pass
    game = Game()
    assert ants.enter(game) and game.said == [] and game.held == [{"s"}]


def ant_engine(monkeypatch, gains, tickets=0, passes=1, allowed=True):
    """An engine whose quest wants 1000 pollen and gets `gains`, one for each try."""
    from types import SimpleNamespace
    from honeyloop import engine
    from honeyloop.quests import Objective, Quest, State
    me = engine.Engine.__new__(engine.Engine)
    have = [passes, 0]  # passes, pollen
    quest = lambda: Quest("black", State.ACTIVE, "T", (
        Objective("kill", "ants", have[1] >= 1000, have[1], 1000, "pollen"),))
    me.game = SimpleNamespace(press_e=lambda: 3000, frame=lambda: None,
                              at_hive=lambda: True, face_hives=lambda: True,
                              banner=lambda i: "Spend 1 Ant Pass" if have[0] else "You need 1 Ant Pass")
    me.cfg = {"priority": {}, "quests": {"ants": allowed, "tickets": tickets}}
    me.detector, me.tickets, me.account, me.said, me.quests = None, 0, None, [], [quest()]
    me.log = me.said.append
    me.respawn = lambda why: None
    me.route = lambda *a: None
    me.read_quests = lambda names=None: setattr(me, "quests", [quest()])
    monkeypatch.setattr(engine.travel, "follow", lambda *a: None)
    monkeypatch.setattr(ants, "walk", lambda *a: None)

    def buy(game, most):
        have[0] += 1
        return 10

    def play(*a):
        have[0] -= 1
        have[1] += gains.pop(0)
        return {"round": 9, "score": 43, "pollen": 175000, "seconds": 141}
    monkeypatch.setattr(ants, "buy", buy)
    monkeypatch.setattr(ants, "play", play)
    return me


def test_buys_passes_until_the_quest_is_done(monkeypatch):
    me = ant_engine(monkeypatch, [400, 400, 400, 400], tickets=100)
    assert me.ants(None, "antpass") == "played"
    assert me.tickets == 20 and any("about 2 more tries" in t for t in me.said)


def test_never_spends_more_tickets_than_allowed(monkeypatch):
    me = ant_engine(monkeypatch, [1] * 20, tickets=25)
    me.ants(None, "antpass")
    assert me.tickets == 20
    me = ant_engine(monkeypatch, [1], tickets=0, passes=0)
    assert me.ants(None, "antpass") == 3000 and me.tickets == 0  # waits for the free one
    me = ant_engine(monkeypatch, [1] * 5, tickets=100, allowed=False)
    assert me.ants(None, "antpass") == "played" and me.tickets == 0


def test_two_ant_goals_in_one_quest_are_kept_apart():
    from honeyloop.questlog import Line, Log
    log = Log()
    texts = ["Eager Exterminator", "Defeat 50 Ants. Complete!", "Defeat 28 Fire Ants. 3/28",
             "Collect 10.000.000Pollen from theAnt Field.6,062,982/10.000,000"]
    log.add([Line(t, 40 * i + 10, 40 * i + 30) for i, t in enumerate(texts)], 1000)
    goals = list(next(iter(log.quests.values())).values())
    assert [(o.done, o.have, o.need) for o in goals] == [
        (True, 0, 0), (False, 3, 28), (False, 6062982, 10_000_000)]


def test_gives_way_to_an_ant_that_walks_towards_us():
    arena = Arena({}, row=LANES[1])
    arena.track([(6.0, 0.0, False)], 0)
    out = arena.track([(5.2, 0.0, False)], .1)
    assert out[1][0] < 2  # half a second later it is here
    assert "d" not in arena.step((), .1, out)


def test_keeps_further_from_a_giant():
    calm, scared = Arena({}, row=LANES[1]), Arena({}, row=LANES[1])
    assert calm.step((), 0, [(-4.5, 0, False)]) == ("d",)
    for a in (calm, scared):
        a.goal = (LANES[1], -4)
    assert calm.step((), 0, [(-6.4, 0, False)]) == ("a",)
    assert scared.step((), 0, [(-6.4, 0, True)]) != ("a",)


def test_place_is_found_in_the_picture_and_corrects_our_own_count():
    arena = Arena({}, row=6, col=-8)
    place = ants.own_place(cv2.imread(str(HERE / "ant_door_front.jpg")))
    for _ in range(6):
        arena.found(*place)
    assert abs(arena.row - 1.9) < .3 and abs(arena.col - 2.4) < .5
    arena.found(None, None)
    assert abs(arena.row - 1.9) < .3


def test_stays_out_of_the_front_lane_once_mowers_come():
    arena, now = Arena({"coin": 5}), 0
    arena.mowers()
    walk(arena, 1.5)
    for _ in range(300):
        arena.moved(arena.step([("coin", 1, 0, LANES[0] - arena.row)], now), .7)
        now += .1
        assert arena.lane(arena.row) != 0 and abs(arena.col) <= 7
    arena.red([ants.DOORS[0] - arena.row], now)
    assert not arena.safe(0, now + 60)


def test_stands_against_the_back_wall_while_a_mower_is_in_the_middle():
    arena = Arena({}, row=LANES[1])
    arena.mowers()
    arena.red([ants.DOORS[1] - arena.row], 0)
    now = walk(arena, 1.3)
    while now < 4.5:
        arena.moved(arena.step([], now, [(3, -1, False)]), .7)
        now += .1
        assert arena.row > 10


def test_sees_a_mower_whose_door_was_out_of_view():
    image = cv2.imread(str(HERE / "ant_mower.jpg"))
    row, col = ants.own_place(image)
    arena = Arena({}, row=row, col=col)
    arena.seen_mowers(ants.find_mowers(image), 0)
    assert list(arena.danger) == [1]
    walk(arena, .9)
    assert arena.clear(arena.row, .1)
    for name in ("front", "middle", "back", "none"):
        assert ants.find_mowers(cv2.imread(str(HERE / f"ant_door_{name}.jpg"))) == []


def test_keep_old_waits_for_the_window_and_checks_that_it_closed():
    from types import SimpleNamespace
    box = [[800, 580], [1000, 580], [1000, 610], [800, 610]]
    pages, clicks = [[], [[box, "Keep Old", 1], [box, "Replace", 1]], [[box, "KeepOld", 1]], []], []
    game = SimpleNamespace(frame=lambda: None, wait=lambda s: None,
                           reader=SimpleNamespace(ocr=lambda i: (pages.pop(0), 0)),
                           mouse=lambda x, y, click: clicks.append((x, y)))
    assert ants.keep_old(game) and clicks == [(900, 595)] * 2


def test_health_bar():
    import numpy as np
    image = np.full((1009, 1920, 3), (20, 70, 22), np.uint8)
    assert ants.health(image) == 1  # hidden: full
    image[12:28, 1784:1904] = (90, 81, 71)
    assert ants.health(image) < .05
    image[12:28, 1784:1844] = (30, 233, 194)
    assert abs(ants.health(image) - .5) < .03
