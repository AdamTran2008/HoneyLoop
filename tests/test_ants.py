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
    arena = Arena({}, row=1.87)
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
        seen.add((arena.lane(arena.row), round(arena.col / 4)))
    assert len(seen) >= 10


def test_reads_the_board():
    assert ants.board(["Time:4:35", "Round:3", "6,122/8,000", "Score:13", "+112"]) == {
        "left": 275, "round": 3, "pollen": 6122, "goal": 8000, "score": 13}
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


@pytest.mark.parametrize("result, said", [
    ({"round": 9, "score": 43, "pollen": 175000, "seconds": 141}, "played"),
    ({"round": 0, "score": 0, "pollen": 0, "seconds": 15}, "it didn't start"), (None, "no prompt")])
def test_the_job_says_what_happened(monkeypatch, result, said):
    from types import SimpleNamespace
    from honeyloop.engine import Engine
    walked, log = [], []
    game = SimpleNamespace(press_e=lambda: True, hold=lambda k: None, travel=walked.append,
                           release=lambda: None, wait=lambda s: None)
    me = SimpleNamespace(game=game, detector=None, cfg={"priority": {}}, log=log.append)
    monkeypatch.setattr(ants, "play", lambda *a: result)
    assert Engine.ants(me, None, "antpass").startswith(said)
    assert walked == [12, 4] and bool(log) == (said == "played")
