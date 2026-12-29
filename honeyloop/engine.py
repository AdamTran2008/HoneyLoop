"""The routine: read quests -> pick a field -> farm it properly -> WALK home -> convert.

Respawning throws away pollen, so it is only allowed when we are lost or carrying nothing.
"""
import time
from dataclasses import replace

from . import travel
from .policy import Gatherer
from .quests import GiverPolicy, State, field_work, next_field
from .travel import Account, RouteError, key_of


class Engine:
    IDLE_LIMIT = 25         # seconds without the pollen number changing = not in the field
    RETRACE_AFTER = 5       # seconds without it changing = go back the way we came
    MAX_FAILS = 2           # then skip that field for the rest of the session

    def __init__(self, game, cfg, detector=None, log=print, status=lambda *_: None,
                 clock=time.perf_counter, claimed=lambda slot: None):
        self.game, self.cfg, self.detector = game, cfg, detector
        self.log, self.status, self.clock, self.claimed = log, status, clock, claimed
        a = cfg["account"]
        self.account = Account(a["bees"], a["hive_slot"], a["move_speed"], a["red_cannon"])
        self.givers, self.fails, self.blocked = GiverPolicy(), {}, set()
        self.quests, self.rotation, self.respawns = [], 0, 0
        self.quests_at, self.field_time = None, 0.0

    # --- quests -----------------------------------------------------------------------
    def read_quests(self, names=None):
        """With `names`, only those are looked up (faster) and the others stay as they were."""
        names = names or self.cfg["quests"]["givers"]
        kept = [q for q in self.quests if q.giver not in names]
        self.quests = kept + (self.game.read_quests(names) if names else [])
        self.quests_at = self.clock()
        for q in self.quests:
            left = [f"{o.action} {o.target}" for o in q.objectives if not o.done]
            self.log(f"{q.giver}: {q.state.value} {q.title} {'- left: ' + ', '.join(left) if left else ''}")

    def visit_givers(self):
        """Called at the hive with an empty backpack, so respawning afterwards is free."""
        for q in list(self.quests):
            visit = self.givers.should_visit(q, self.clock())
            if not visit and q.state in (State.MISSING, State.COMPLETE):
                self.read_quests()  # confirm before spending a trip
                q = next(x for x in self.quests if x.giver == q.giver)
                visit = self.givers.should_visit(q, self.clock())
            if not visit:
                continue
            self.status("Quest giver", q.giver.title())
            try:
                travel.follow(travel.plan("gtq", q.giver, self.account), self.account, self.game)
                if not self.game.talk():
                    self.log(f"{q.giver}: reached the end of the route but saw no prompt")
            except RouteError as e:
                self.log(f"{q.giver}: {e}")
            self.givers.went(q)
            self.go_home(None)
            self.read_quests()

    # --- moving -----------------------------------------------------------------------
    def respawn(self, why):
        self.log(f"Respawning: {why}")
        self.respawns += 1
        for _ in range(3):
            if self.game.respawn():
                return
        raise RuntimeError("Couldn't find the hive after 3 respawns. Check the hive slot setting.")

    def start_at_hive(self):
        """Claims a hive if we have none. Never respawns before trying that."""
        if self.game.at_hive():
            return
        self.status("Choosing a hive", "")
        skip = set()
        for _ in range(4):
            slot = self.game.claim_hive(skip)
            if slot:
                self.log(f"Claimed hive {slot}")
                self.account = replace(self.account, hive_slot=slot)
                self.claimed(slot)
                return
            if self.game.tried:
                self.log(f"Couldn't claim hive {self.game.tried}, trying another")
                skip.add(self.game.tried)
            else:
                skip.clear()
            # Resets to our own hive if we have one, otherwise to spawn to try again.
            self.respawns += 1
            if self.game.respawn():
                return
        raise RuntimeError("Couldn't get a hive. Stand at your hive, or rejoin, and start again.")

    def read_speed(self):
        self.status("Reading your move speed", "")
        speed = self.game.read_speed()
        if speed:
            self.account = replace(self.account, move_speed=speed)
            self.log(f"Move speed: {speed:g}")
        else:
            self.log(f"Couldn't read the move speed, using {self.account.move_speed:g} from Settings")

    def go_home(self, field):
        if self.game.at_hive():
            return
        if field is None:
            return self.respawn("backpack is empty, this is the quickest way home")
        self.status("Walking home", field)
        try:
            travel.follow(travel.plan("wf", field, self.account), self.account, self.game)
            if self.game.find_hive():
                return
            why = "walked home but couldn't find the hive pad"
        except RouteError as e:
            why = str(e)
        self.respawn(why)

    # --- farming ----------------------------------------------------------------------
    def default_field(self):
        plan = self.cfg["plan"]["fields"]
        usable = [f for f in plan if travel.reachable(f[0], self.account)
                  and key_of(f[0]) not in self.blocked]
        return usable[self.rotation % len(usable)] if usable else ["Sunflower", 15]

    def farm(self, field, minutes):
        """Returns why we stopped: full / done / time / not_a_field / drifted."""
        g = Gatherer(self.cfg["gather"], self.cfg["priority"])
        plan, game = self.cfg["plan"], self.game
        start = last = self.clock()
        game.pollen_changed()
        rose = start
        questing = bool(field_work(self.quests, self.account, self.blocked)[field])
        held, full, gathered, hopped = (), 0, False, start
        self.status("Gathering", field)
        try:
            while True:
                image = game.frame()
                found = self.detector(image) if self.detector else []
                now = self.clock()
                if held:
                    g.moved(held, now - last, self.account.move_speed * (1 + 0.1 * game.haste()))
                last = now
                game.swing(True)
                held = g.step(found, image.shape[1], image.shape[0])
                game.hold(held)
                bag, spent = game.backpack(), now - start
                if game.pollen_changed():
                    gathered, rose = gathered or now > start + 1, now
                    g.returning = False
                elif gathered and now - rose > self.RETRACE_AFTER:
                    if not g.returning:
                        self.log(f"{field}: no pollen, going back the way we came")
                        g.returning = True
                    if now - hopped > 1:  # there may be a ledge on the way
                        hopped = now
                        game.tap("space")
                full = full + 1 if bag is not None and bag >= plan["max_backpack"] else 0
                if full >= 3:  # one odd frame is not a full backpack
                    return "full"
                if bag is None and spent > plan["max_minutes_without_convert"] * 60:
                    return "full"
                if now - rose > self.IDLE_LIMIT and bag is not None:
                    return "drifted" if gathered else "not_a_field"
                if questing and self.quests_due():
                    game.release()
                    held = ()
                    self.read_quests([q.giver for q in self.quests if q.state is State.ACTIVE])
                    last = rose = self.clock()
                    if any(q.state is State.UNREADABLE for q in self.quests):
                        continue  # don't abandon a field because of a bad reading
                    if not field_work(self.quests, self.account, self.blocked)[field]:
                        return "done"
                if not questing and self.field_time + spent > minutes * 60:
                    return "time"
        finally:
            game.release()
            if not questing:
                self.field_time += self.clock() - start

    def quests_due(self):
        every = self.cfg["quests"]["check_minutes"] * 60
        return self.quests_at is None or self.clock() - self.quests_at > every

    def convert(self):
        self.status("Converting", "")
        if self.game.bag_done():
            return
        self.game.tap("e")
        start = self.clock()
        while self.clock() - start < 300:
            self.game.wait(1)
            if self.game.bag_done():
                return
        self.log("Still making honey after 5 minutes, carrying on")

    def cycle(self, current=None):
        """One trip. Returns the field to come back to, or None to choose again."""
        if current is None or self.quests_due():
            self.read_quests()
            if field_work(self.quests, self.account, self.blocked)[current]:
                pass  # still useful here: finish this field before visiting anyone
            else:
                current = None
        if current is None:
            self.visit_givers()
        name, minutes = self.default_field()
        field = next_field(self.quests, self.account, current, name, self.blocked)
        self.status("Travelling", field)
        reason = "not_a_field"
        try:
            travel.follow(travel.plan("gtf", field, self.account), self.account, self.game)
            reason = self.farm(field, minutes)
        except RouteError as e:
            self.log(str(e))
        self.log(f"{field}: {reason}")
        if reason == "not_a_field":
            self.fails[field] = self.fails.get(field, 0) + 1
            if self.fails[field] >= self.MAX_FAILS:
                self.blocked.add(field)
                self.log(f"Skipping {field} for this session: couldn't reach it twice")
            self.go_home(None)
            return None
        self.fails.pop(field, None)
        if reason == "drifted":  # the walk home starts in the field, so it can't work from here
            self.respawn("no pollen for a while, so we must have left the field")
            return field
        self.go_home(field)
        self.convert()
        if reason == "time":
            self.rotation += 1
            self.field_time = 0.0
        return field if reason == "full" else None

    def run(self):
        try:
            self.start_at_hive()
            self.convert()
            self.read_speed()
            current = None
            while True:
                current = self.cycle(current)
        finally:
            self.game.release()
