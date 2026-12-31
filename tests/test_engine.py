"""Plays the whole routine against a fake game with a fake clock."""
import numpy as np
import pytest

from honeyloop import hive, travel
from honeyloop.config import load
from honeyloop.engine import Engine
from honeyloop.jobs import Board
from honeyloop.quests import GiverPolicy, Objective, Quest, State, next_field
from honeyloop.travel import FIELD_BEES, Account


def acct(bees=10, cannon=False, slot=3):
    return Account(bees, slot, 20.0, cannon)


def quest(state=State.ACTIVE, *objs, giver="black", title="T"):
    return Quest(giver, state, title, tuple(objs))


def want(t, done=False):
    return Objective("collect", t, done)


# --- quests --------------------------------------------------------------------------
def test_unreadable_never_sends_us_to_the_giver():
    p = GiverPolicy()
    q = quest(State.UNREADABLE)
    assert not any((p.saw(q, t), p.should_visit(q, t))[1] for t in range(50))


def test_quest_started_by_hand_is_farmed_not_restarted():
    q = quest(State.ACTIVE, want("Sunflower", True), want("Dandelion"))
    p = GiverPolicy()
    assert not any((p.saw(q, t), p.should_visit(q, t))[1] for t in range(5))
    assert next_field([q], acct()) == "dandelion"


def test_needs_two_readings_then_backs_off():
    p, q = GiverPolicy(), quest(State.MISSING)
    seen = lambda t: (p.saw(q, t), p.should_visit(q, t))[1]
    assert not seen(0)
    assert seen(1)
    p.went(q)
    assert not any(seen(t) or p.wants(q, t) for t in range(2, 600, 20))
    assert seen(700)
    p.went(q, talked=True)  # the bear answered but had nothing for us
    assert not any(seen(t) for t in range(701, 4300, 60))
    assert seen(4400)


def test_stays_until_field_is_finished():
    q = quest(State.ACTIVE, want("Sunflower"), want("Clover"))
    assert next_field([q], acct(), current="clover") == "clover"
    q = quest(State.ACTIVE, want("Sunflower"), want("Clover", True))
    assert next_field([q], acct(), current="clover") == "sunflower"


def test_picks_field_serving_most_objectives():
    a = quest(State.ACTIVE, want("Sunflower"), want("Blue"))
    b = quest(State.ACTIVE, want("Bamboo"), giver="bucko")
    assert next_field([a, b], acct()) == "bamboo"


def test_never_picks_locked_or_blocked_field():
    q = quest(State.ACTIVE, want("Pepper"))
    assert next_field([q], acct(5), default="clover") == "clover"
    q = quest(State.ACTIVE, want("Red"))
    assert next_field([q], acct(5), blocked={"strawberry"}) == "mushroom"


# --- travel --------------------------------------------------------------------------
@pytest.mark.parametrize("bees", [0, 5, 10, 15, 25, 35, 50])
@pytest.mark.parametrize("cannon", [False, True])
def test_every_unlocked_field_has_a_route_both_ways(bees, cannon):
    for f in FIELD_BEES:
        a = acct(bees, cannon)
        if travel.reachable(f, a):
            for kind in ("gtf", "wf"):
                for slot in range(1, 7):
                    steps = travel.plan(kind, f, acct(bees, cannon, slot))
                    assert steps and (cannon or ["cannon"] not in steps)


class Keys:
    def __init__(self):
        self.held, self.time = set(), 0

    def down(self, k): self.held.add(k)
    def up(self, k): self.held.discard(k)
    def tap(self, k): pass
    def wait(self, s): self.time += s
    def find_cannon(self): return True


def test_routes_release_every_key():
    for kind in ("gtf", "wf", "gtq"):
        for place in travel.DATA["routes"][kind]:
            io = Keys()
            travel.follow(travel.plan(kind, place, acct(50, True)), acct(50, True), io)
            assert not io.held and io.time > 1


# --- hive ----------------------------------------------------------------------------
def test_hive_protects_valuable_bees():
    goal = hive.Goal("blue", 1.0)
    bees = [hive.Bee("Spicy"), hive.Bee("Basic", gifted=True), hive.Bee("Tabby"),
            hive.Bee("SomethingNew"), hive.Bee("Bubble"), hive.Bee("Rad")]
    assert hive.next_slot(bees, goal, 10) == 5
    assert hive.next_slot(bees[:5], goal, 10) is None


def test_hive_stops_at_target_or_without_jelly():
    goal = hive.Goal("red", 0.5)
    bees = [hive.Bee("Fire"), hive.Bee("Basic")]
    assert hive.next_slot(bees, goal, 10) is None
    assert hive.next_slot([hive.Bee("Basic")] * 2, goal, 0) is None
    assert hive.keep(hive.Bee("Rage"), goal) and not hive.keep(hive.Bee("Bubble"), goal)


# --- the whole routine ---------------------------------------------------------------
class FakeGame(Keys):
    """The backpack fills while swinging; `quests` changes as simulated time passes."""

    def __init__(self, quests, fill=0.5, walk_home_works=True, dead_fields=()):
        super().__init__()
        self.quests, self.fill, self.bag = quests, fill, 0.0
        self.swinging, self.home, self.walk_ok = False, True, walk_home_works
        self.lost_pollen, self.talks, self.reads, self.dead = 0.0, 0, 0, dead_fields
        self.field, self.visits, self.free = None, [], None

    def frame(self):
        self.time += 0.5
        if self.swinging and self.field not in self.dead:
            self.bag = min(100, self.bag + self.fill * 0.5)
        return np.zeros((100, 100, 3), np.uint8)

    def haste(self): return 0
    def planter_here(self): return None
    def let_go_after(self, seconds): pass
    def pace(self): return 28.0
    def pollen_changed(self):
        changed, self.seen = self.bag != getattr(self, "seen", None), self.bag
        return changed

    def backpack(self): return self.bag
    def honey(self): return None
    def field_messages(self, image): return []
    def bag_done(self): return self.bag == 0
    def swing(self, on): self.swinging, self.home = on, False
    def hold(self, keys): pass
    def release(self): self.swinging = False
    def at_hive(self): return self.home
    def claim_hive(self, skip=()): return self.free
    tried = None
    def find_hive(self):
        self.home = self.walk_ok
        return self.home

    def respawn(self):
        self.lost_pollen += self.bag
        self.bag, self.home = 0.0, True
        return True

    def tap(self, k):
        if k == "e" and self.home:
            self.bag = 0.0

    speed = 20.0
    def monsters(self, image): return []
    def boss(self, image): return None
    def news(self, image): return ""
    def night(self, image): return None
    def read_stats(self, everything=False): return [{"move_speed": 28.0}] * 2
    def read_bees(self): return [{"bees": 41.0}] * 2
    def measure_slot(self): return 2
    def at_last_hive(self): return False
    def press_e(self, *words, seek=True): return True
    def leave_trade(self): return False
    def has_prompt(self): return True
    def locked(self): return False
    def end_talk(self): return True
    event_quests = ()
    died = False
    def other_prompt(self): return None

    def talk(self, name=None):
        self.talks += 1
        self.home = False
        return True

    def read_quests(self, givers):
        self.reads += 1
        return self.quests(self)


def engine(game, **account):
    cfg = load(settings=None)
    cfg["account"].update(account)

    def status(state, detail=""):
        if state == "Gathering":
            game.field = detail
            game.visits.append(detail)
    cfg["quests"]["event"] = False  # has its own tests
    cfg["auto"].update(bees=False, move_speed=False)  # the stats have their own tests
    return Engine(game, cfg, clock=lambda: game.time, log=lambda *_: None, status=status,
                  board=Board(cfg, file=None, now=lambda: game.time))


def play(e, cycles):
    current = None
    for _ in range(cycles):
        current = e.cycle(current)


def test_partial_quest_no_restart_no_reset_no_early_leave():
    def quests(g):
        return [quest(State.ACTIVE, want("Clover", g.time > 1500), want("Sunflower", g.time > 3000))]
    g = FakeGame(quests)
    play(engine(g), 12)
    assert g.talks == 0 and g.lost_pollen == 0
    first_other = next(i for i, f in enumerate(g.visits) if f != g.visits[0])
    assert first_other > 1 and len(set(g.visits[:first_other])) == 1
    assert g.visits[0] not in g.visits[first_other:first_other + 3]


def test_drifting_out_of_the_field_resets_instead_of_wandering():
    class Drifts(FakeGame):
        def frame(self):
            image = super().frame()
            if self.respawns == 0 and self.time > 30:
                self.bag = min(self.bag, 5.0)  # stuck: the number no longer changes
            return image
        respawns = 0
        def respawn(self):
            self.respawns += 1
            return super().respawn()
    g = Drifts(lambda g: [quest(State.ACTIVE, want("Sunflower"))])
    e = engine(g)
    assert e.cycle(None) == "sunflower" and g.respawns == 1 and g.time < 80
    e.cycle("sunflower")
    assert g.respawns == 1 and e.blocked <= {"mountaintop"}


def test_slipping_out_of_the_field_walks_back_without_losing_pollen():
    class Slips(FakeGame):
        hops = out = 0
        def frame(self):
            image = super().frame()
            if 30 < self.time and self.hops < 3:  # outside until it has walked back a bit
                self.bag = min(self.bag, 10.0)
            return image
        def tap(self, k):
            self.hops += k == "space"
            super().tap(k)
    g = Slips(lambda g: [quest(State.ACTIVE, want("Sunflower"))])
    e = engine(g)
    e.cycle(None)
    assert g.hops >= 3 and g.lost_pollen == 0 and e.respawns == 0


def test_waits_for_the_bees_even_when_the_bar_shows_zero():
    class Slow(FakeGame):
        left = 0
        def tap(self, k): self.left, self.bag = 20, 0.0
        def wait(self, s): self.time, self.left = self.time + s, self.left - s
        def bag_done(self): return self.left <= 0 and self.bag == 0
    g = Slow(lambda g: [])
    g.bag = 50.0
    engine(g).convert()
    assert g.left <= 0 and g.time >= 20


def test_unreadable_log_keeps_farming():
    g = FakeGame(lambda g: [quest(State.UNREADABLE)])
    play(engine(g), 8)
    assert g.talks == 0 and len(g.visits) == 8 and g.lost_pollen == 0


def test_giver_that_never_responds_is_not_spammed():
    g = FakeGame(lambda g: [quest(State.MISSING)])
    play(engine(g), 10)
    assert 1 <= g.talks <= 1 + g.time / GiverPolicy.COOLDOWN


def test_rotation_moves_on_even_when_bag_fills_quickly():
    g = FakeGame(lambda g: [], fill=1.0)
    play(engine(g), 25)
    assert {"sunflower", "dandelion"} <= set(g.visits)


def test_unreachable_field_is_given_up_after_two_tries():
    g = FakeGame(lambda g: [quest(State.ACTIVE, want("Clover"), want("White"))],
                 dead_fields={"clover"})
    play(engine(g), 8)
    assert g.visits.count("clover") <= 2 and g.visits[-1] != "clover"


def test_respawns_only_when_lost():
    g = FakeGame(lambda g: [], walk_home_works=False)
    e = engine(g)
    e.slot_at = g.time  # the hive number was just checked
    play(e, 1)
    assert e.respawns == 1


def test_claims_a_hive_instead_of_respawning():
    g, told = FakeGame(lambda g: []), []
    e = engine(g)
    g.home, g.free, e.claimed = False, 5, told.append
    e.start_at_hive()
    assert told == [5] and e.account.hive_slot == 5 and e.respawns == 0
    g.free = None
    e.start_at_hive()
    assert e.respawns == 1


def test_messages_for_discord():
    from honeyloop.jobs import JOBS
    g = FakeGame(lambda _: [quest(State.COMPLETE, want("Clover", True), title="Old")])
    e, said = engine(g), []
    e.notify = lambda *a: said.append(a)

    def talk(name=None):
        g.quests = lambda _: [quest(State.ACTIVE, want("Clover"), title="New")]
        return True
    g.talk = talk
    e.read_quests()
    for _ in range(3):
        e.visit_givers()
    assert said == [("quests", "Quest handed in: Old", "New quest: New")]
    for job, result in (("ladybug", "killed"), ("mondo", "killed"),
                        ("mondo", "died, it had 25% health left"), ("clock", "no prompt")):
        e.report_job(JOBS[job], "clover", result)
    assert [s[0] for s in said[1:]] == ["jobs", "trouble"]  # every ladybug would be too much
    assert list(e.done.values()) == [1, 1]


def test_waiting_errands_get_a_turn_although_the_bag_never_fills():
    class Converts(FakeGame):  # bees that make honey in the field
        def frame(self):
            image = super().frame()
            self.bag = min(self.bag, 30 + self.time % 3)
            return image
    g = Converts(lambda g: [quest(State.ACTIVE, want("Clover"))])
    e = engine(g)
    e.cfg["jobs"].update(on=["clock"], interrupt=[])
    e.cfg["planters"]["on"] = False
    waiting = e.board.due(e.account)
    assert waiting
    e.board.due = lambda *a, interrupting=False, **k: [] if interrupting else waiting
    e.read_quests()
    assert e.farm("clover", 15) == "errands" and e.STAY < g.time < e.STAY + 60
