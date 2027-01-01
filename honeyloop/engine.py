"""The routine: do what is due -> read quests -> farm a field properly -> WALK home -> convert.

Respawning throws away pollen, so it is only allowed when we are lost or carrying nothing.
"""
import re
import time
import traceback
from dataclasses import replace

from . import ants, hive, travel
from .ground import Ground, path_is_behind
from .jobs import BOOSTS, HOPS, HOUR, JOBS, MIN, Board, Task
from .policy import Gatherer, keys_for
from .quests import GIVERS, GiverPolicy, State, field_work, minutes as minutes_left, needs_goo, next_field, reason, short, with_forgotten, worth_it
from .questlog import Referee
from .server import Lost, others
from .stats import Watch
from .travel import FIELD_BEES, Account, RouteError, key_of


AUTO = {"types": "red_cannon"}  # which switch in [auto] a stat belongs to, if not its own
LABELS = {"move_speed": "Move speed", "bees": "Bees", "types": "Bee types"}


def goal_name(o):
    if o.action == "collect":
        return "Pollen" if o.target == "any" else f"{travel.title(o.target)} pollen"
    if o.action == "goo":
        return "Goo" if o.target == "any" else f"{travel.title(o.target)} goo"
    if o.target == "ants":
        return "Ant Field pollen" if o.what == "pollen" else "Ants"
    return JOBS[o.target].label if o.target in JOBS else o.target[:60]


class Engine:
    IDLE_LIMIT = 25         # seconds without the pollen number changing = not in the field
    RETRACE_AFTER = 5       # seconds without it changing = go back the way we came
    REST = 3600             # seconds to leave a field alone after dying or getting lost there twice
    MAX_FAILS = 2           # then skip that field for the rest of the session
    avoid, place = frozenset(), None
    ERRANDS = 90            # seconds of visits and jobs on one trip home; the rest waits
    STAY = 1200             # seconds in one field before waiting errands get a turn
    EXTRAS = 2              # dispensers and the like on one trip home
    BEES_EVERY = 1800       # seconds between looks at the number of bees
    SLOT_EVERY = 600        # a missed hive makes us check its number again, at most this often

    def __init__(self, game, cfg, detector=None, log=print, status=lambda *_: None,
                 clock=time.perf_counter, claimed=lambda slot: None, stats=lambda values: None,
                 board=None, notify=lambda kind, title, text='': None, leader=lambda: None,
                 hived=lambda bees: None, scene=lambda what: None):
        self.game, self.cfg, self.detector = game, cfg, detector
        self.log, self.status, self.clock, self.claimed = log, status, clock, claimed
        a = cfg["account"]
        self.account = Account(a["bees"], a["hive_slot"], a["move_speed"], a["red_cannon"])
        self.watch = Watch(move_speed=a["move_speed"], bees=a["bees"], types=a["types"])
        self.tell, self.shown, self.notify = stats, {}, notify
        self.leader, self.hived = leader, hived  # an alt's field, and what the hive holds
        self.bees_list, self.hive_at, self.hatching = None, None, True
        self.hop_at, self.hop_seen = float("-inf"), set()
        self.done = {}  # job -> how often, for the reports
        self.tickets = 0  # spent on Ant Passes
        self.event_seen = {}  # title -> how often in a row it was read as complete
        self.gumdrops, self.gummed = 0, float("-inf")  # used, and when we last did
        self.board = board or Board(cfg)
        self.measured_at = self.bees_at = None
        self.dark, self.sprinkled, self.used = 0, None, {}
        self.slot_doubt, self.slot_at = False, float("-inf")
        self.givers, self.fails, self.blocked = GiverPolicy(), {}, set()
        self.slips = []  # when a mistake in the program happened
        self.stayed = True
        self.trouble, self.resting = {}, {}  # field -> when we died or got lost there; until when it rests
        for giver in GIVERS:  # who had no quest for us, also before a restart
            left = self.board.done.get(f"nothing:{giver}", float("-inf")) + self.givers.NOTHING - self.board.now()
            if left > 0:
                self.givers.blocked[giver] = clock() + left
        self.looked = {}  # planter slot -> fields where we already looked for it
        self.quests, self.rotation, self.respawns = [], 0, 0
        self.quests_at, self.field_time = None, 0.0
        self.avoid = set()   # (kind, place) whose cannon route went wrong
        self.boosted = None  # (field, until when)
        self.wish = None     # a field you picked in the app, farmed on the next trip
        self.farmed = False  # quests and farming come before dispensers
        self.scene = scene   # told where we go and why, for the app
        self.place = None
        self.trip, self.astray = clock(), (0.0, 0.0)  # studs from the middle after a fight
        self.use_stats()

    # --- quests -----------------------------------------------------------------------
    GUM_EVERY = 5  # seconds; the puddles last a little longer

    def goo_slot(self):
        """The hotbar slot with gumdrops, or 0 when we shouldn't use (more of) them."""
        q = self.cfg["quests"]
        return q["goo"] if self.gumdrops < q["gumdrops"] else 0

    def drop_gum(self, field, now):
        if now - self.gummed > self.GUM_EVERY and self.goo_slot() and needs_goo(self.quests, field):
            if not self.gumdrops:
                self.log(f"Using gumdrops in {field}, a quest needs goo")
            self.gummed = now
            self.gumdrops += 1
            self.game.tap(str(self.goo_slot() or self.cfg["quests"]["goo"]))
            if not self.goo_slot():
                self.log(f"Used {self.gumdrops} gumdrops, the most for this run")

    def read_quests(self, names=None):
        """With `names`, only those are looked up (faster) and the others stay as they were."""
        if not names:
            # Looking for a quest that isn't there means scrolling to the very end every time.
            # So after one full reading, leave out who had nothing until we ask them again.
            nothing = {q.giver for q in self.quests if q.state is State.MISSING and self.board.now()
                       < self.board.done.get(f"nothing:{q.giver}", float("-inf")) + self.givers.NOTHING}
            names = [g for g in self.cfg["quests"]["givers"] if g not in nothing]
        order = self.cfg["quests"]["givers"]
        kept = [q for q in self.quests if q.giver not in names and q.giver in order]
        fresh = self.game.read_quests(names) if names else []
        if not self.goo_slot():  # then goo is up to you, and no reason to farm somewhere
            fresh = [replace(q, objectives=tuple(replace(o, action="other", target=f"{o.target} goo")
                                                 if o.action == "goo" else o for o in q.objectives))
                     for q in fresh]
        old = {q.giver: q for q in self.quests}
        fresh = [with_forgotten(q, old.get(q.giver)) for q in fresh]
        self.quests = sorted(kept + fresh,
                             key=lambda q: order.index(q.giver) if q.giver in order else 99)
        self.quests_at = self.clock()
        for q in self.game.event_quests:
            n = self.event_seen.get(q.title, 0)
            self.event_seen[q.title] = n + 1 if q.state is State.COMPLETE else 0
        for q in self.quests:
            if q.giver in names:
                self.givers.saw(q, self.quests_at)
            left = [f"{o.action} {o.target}" for o in q.objectives if not o.done]
            self.log(f"{q.giver}: {q.state.value} {q.title} {'- left: ' + ', '.join(left) if left else ''}")

    # --- telling the app ----------------------------------------------------------------
    def show(self, kind, place, title, why, via=""):
        """What we do now, why, and what comes after it."""
        self.place = {"kind": kind, "place": key_of(place), "title": title, "why": why, "via": via,
                      "seconds": 0}
        self.scene({**self.place, "next": self.upcoming(kind),
                    "quests": [{"giver": q.giver, "state": q.state.value, "title": q.title, "goals": [
                        {"name": goal_name(o), "done": o.done, "have": o.have, "need": o.need}
                        for o in q.objectives]} for q in self.quests]})

    def upcoming(self, kind):
        """The next few stops as (kind, place, title, why)."""
        out = [] if kind == "hive" else [("hive", "hive", "Hive", "Make honey")]
        for q in self.quests:
            if q.state in (State.COMPLETE, State.MISSING) and kind != "bear":
                out.append(("bear", q.giver, GIVERS[q.giver][0],
                            f"Hand in {q.title}" if q.state is State.COMPLETE else "Get a quest"))
        for t in self.board.due(self.account, self.quests, self.dark >= 3)[:2]:
            if t.stops[0][1] != self.place["place"]:
                out.append(("job", t.stops[0][1], t.job.label, self.job_reason(t.job)))
        if kind != "field":
            field = self.next_field(None)
            out.append(("field", field, travel.title(field), self.why(field)))
        return out[:4]

    def job_reason(self, job):
        for q in self.quests:
            if q.state is State.ACTIVE:
                for o in q.objectives:
                    if o.action == "kill" and o.target == job.key and not o.done:
                        left = f"{o.need - o.have:,} more" if o.need > o.have else "these"
                        return f"{GIVERS[q.giver][0]} needs {left}."
        if job.key in BOOSTS:
            return "A quest needs a field that it can boost."
        return {"planters": "Looking after your planters."}.get(job.group, "Switched on under Jobs, and ready.")

    # --- walking ------------------------------------------------------------------------
    def go(self, kind, place):
        """Take the fastest route. Returns True if it was a short cut (the red cannon or a glide),
        so there is a safer way. A cannon route that goes wrong is walked from then on."""
        steps = travel.best(kind, place, self.account, self.avoid)
        cannon = ["cannon"] in steps
        if self.place:  # so the app can show the trip while it happens
            self.scene({"via": "cannon" if cannon else "", "seconds": travel.duration(steps, self.account)})
        try:
            travel.follow(steps, self.account, self.game)
        except RouteError:
            if cannon:
                self.no_cannon(kind, place)
            raise
        return cannon or bool(steps) and travel.is_short_cut(kind, place, self.account, steps)

    def no_cannon(self, kind, place):
        self.avoid.add((kind, key_of(place)))
        self.log(f"The short cut to {place} went wrong, so I'll walk there from now on")

    def busy(self):
        """Enough errands for this trip: farming is what makes honey."""
        return self.clock() - self.trip > self.ERRANDS

    def visit_givers(self):
        """Called at the hive with an empty backpack, so respawning afterwards is free."""
        def look(giver):  # one look answers for everyone we may visit
            self.read_quests([x.giver for x in self.quests
                              if x.giver == giver or self.givers.wants(x, self.clock())])
        first = sorted(self.quests, key=lambda q: q.state is not State.COMPLETE)
        for giver in [q.giver for q in first]:
            if self.busy():
                return
            q = next(x for x in self.quests if x.giver == giver)  # as last read
            if self.account.bees < travel.GIVER_BEES.get(giver, 0):
                continue
            visit = self.givers.should_visit(q, self.clock())
            if not visit and self.givers.wants(q, self.clock()):
                look(giver)  # confirm before spending a trip
                q = next(x for x in self.quests if x.giver == giver)
                visit = self.givers.should_visit(q, self.clock())
            if not visit:
                continue
            self.status("Quest giver", q.giver.title())
            done = q.state is State.COMPLETE
            self.show("bear", q.giver, f"Visiting {GIVERS[q.giver][0]}",
                      f"{q.title} is finished, so it gets handed in." if done else "To pick up the next quest.")
            talked = False
            try:
                self.go("gtq", q.giver)
                talked = self.game.talk(q.giver)
                if talked and done:  # that handed it in; asking again gets the next one
                    self.game.wait(1.5)
                    self.game.talk(q.giver)
                if not talked:
                    self.log(f"{q.giver}: reached the end of the route but saw no prompt")
            except RouteError as e:
                self.log(f"{q.giver}: {e}")
            self.givers.went(q, talked)
            if talked:  # the daily question about event quests is answered as well
                self.board.done[f"hello:{giver}"] = self.board.now()
                self.board.save()
            self.go_home(None)
            look(giver)
            now = next((x for x in self.quests if x.giver == q.giver), None)
            if talked and now and q.state is now.state is State.MISSING:
                self.board.done[f"nothing:{giver}"] = self.board.now()
                self.board.save()
            if q.state is State.COMPLETE and now and now.state in (State.ACTIVE, State.MISSING):
                self.scene({"cheer": {"giver": q.giver, "title": q.title}})
                self.notify("quests", f"Quest handed in: {q.title}",
                            f"New quest: {now.title}" if now.state is State.ACTIVE else "")

    DAILY = 20 * HOUR

    def visit_for_event(self):
        """Hand in finished event quests, and greet every giver once a day: during an event they
        have a second quest beside the normal one. One of them on each trip."""
        if not self.cfg["quests"]["event"] or self.busy():
            return
        now, done = self.board.now(), self.board.done
        ready = [q for q in self.game.event_quests if self.event_seen.get(q.title, 0) >= 2
                 and now > done.get(f"event:{q.giver}", float("-inf")) + HOUR]
        # Who has no quest for us now gets a normal visit, which does the same.
        missing = {q.giver for q in self.quests if q.state is State.MISSING}
        giver = ready[0].giver if ready else next((
            g for g in self.cfg["quests"]["givers"] if g not in missing and now > done.get(f"hello:{g}", float("-inf")) + self.DAILY), None)
        if giver not in GIVERS or self.account.bees < travel.GIVER_BEES.get(giver, 0):
            return
        talked = False
        self.status("Quest giver", giver.title())
        self.show("bear", giver, f"Visiting {GIVERS[giver][0]}",
                  f"{ready[0].title} is finished." if ready else "To ask for an event quest, once a day.")
        try:
            self.go("gtq", giver)
            talked = self.game.talk(giver)
            if talked and ready:
                self.game.wait(1.5)
                self.game.talk(giver)
            self.log(f"{giver}: " + ("asked about event quests" if talked else "no prompt"))
        except RouteError as e:
            self.log(f"{giver}: {e}")
        # Both are tried again in an hour if we never got to talk.
        self.board.done[f"event:{giver}" if ready else f"hello:{giver}"] = (
            now if talked or ready else now - self.DAILY + HOUR)
        self.board.save()
        self.go_home(None)
        self.event_seen.clear()

    # --- moving -----------------------------------------------------------------------
    def respawn(self, why):
        self.log(f"Respawning: {why}")
        self.respawns += 1
        self.sprinkled = None  # the game takes them away
        for _ in range(3):
            if self.game.respawn():
                return
        raise Lost("Couldn't find the hive after 3 respawns")

    def start_at_hive(self):
        """Claims a hive if we have none. Never respawns before trying that.
        Returns True if the hive number is certain, because we just claimed it."""
        self.game.end_talk()  # you may have pressed Start while talking to someone
        if self.game.at_hive():
            return False
        self.status("Choosing a hive", "")
        self.show("hive", "hive", "Choosing a hive", "You have no hive in this server yet.")
        skip = set()
        for _ in range(12):
            slot = self.game.claim_hive(skip)
            if slot:
                self.log(f"Claimed hive {slot}")
                self.account = replace(self.account, hive_slot=slot)
                self.claimed(slot)
                return True
            if self.game.tried:
                self.log(f"Couldn't claim hive {self.game.tried}, trying another")
                skip.add(self.game.tried)
            else:
                skip.clear()
            # Resets to our own hive if we have one, otherwise to spawn to try again.
            self.respawns += 1
            if self.game.respawn():
                return False
        raise Lost("Couldn't get a hive here")  # another server may have a free one

    # --- your stats ---------------------------------------------------------------------
    def measure(self, everything=False):
        """Read the stats at the hive. A changed value is used only after two equal readings."""
        auto, now = self.cfg["auto"], self.clock()
        self.measured_at = now
        readings = []
        self.status("Reading your stats", "")
        if auto["move_speed"] or everything:
            readings += self.game.read_stats(everything)
        if (auto["bees"] or auto["red_cannon"]) and (self.bees_at is None or now - self.bees_at > self.BEES_EVERY):
            readings += self.game.read_bees()
            self.bees_at = now
        verdict = {}
        for reading in readings:
            self.shown.update(reading)
            for name in ("move_speed", "bees", "types"):
                if name in reading and auto[AUTO.get(name, name)]:
                    old = self.watch.values[name]
                    verdict[name] = self.watch.see(name, reading[name])
                    if verdict[name] == "changed":
                        self.measured_at = None  # may be a short boost: look again next trip
                        self.log(f"{LABELS[name]} is now {reading[name]:g} "
                                 f"(was {old:g}), read twice")
        for name, v in verdict.items():
            if v == "again":
                self.log(f"Two readings of {LABELS[name].lower()} didn't agree, keeping "
                         f"{self.watch.values[name]:g} and looking again later")
        if auto["move_speed"] and readings and "move_speed" not in verdict:
            self.log(f"Couldn't read the move speed, keeping {self.watch.values['move_speed']:g}")
        self.use_stats()

    def use_stats(self):
        """Put the values in use everywhere. Switched to manual, your own number wins."""
        a, auto = self.cfg["account"], self.cfg["auto"]
        for name in ("move_speed", "bees"):
            if not auto[name]:
                self.watch.values[name] = a[name]
        v = self.watch.values
        cannon = v["types"] >= travel.CANNON_TYPES if auto["red_cannon"] else a["red_cannon"]
        if cannon and not self.account.red_cannon:
            self.log("The red cannon is unlocked, so it's used wherever it is faster")
        self.account = replace(self.account, move_speed=v["move_speed"], bees=int(v["bees"]),
                               red_cannon=cannon,
                               hive_slot=self.account.hive_slot if auto["hive_slot"] else a["hive_slot"])
        self.game.speed = v["move_speed"]
        self.tell({**self.shown, **v, "hive_slot": self.account.hive_slot})

    def stats_due(self):
        every = self.cfg["auto"]["check_minutes"] * 60
        return self.measured_at is None or self.clock() - self.measured_at > every

    def check_slot(self):
        """For a hive we didn't just claim: is it the one in the settings? The way to the red
        cannon tells. Like every stat, a different answer must come up twice."""
        self.slot_doubt, self.slot_at = False, self.clock()
        if not self.cfg["auto"]["hive_slot"]:
            return
        self.status("Checking which hive is yours", "")
        # from hive 6 the walk is so long that it often ends in the wrong place; the view tells
        if self.account.hive_slot == 6 and self.game.at_last_hive():
            return
        before = None
        for _ in range(5):  # a jump boost can carry us past the cannon's prompt
            slot = self.game.measure_slot()
            if not self.game.find_hive():  # walking back is quicker than a respawn
                self.respawn("back to the hive after measuring")
            last = self.game.at_last_hive()  # the camera faces the hives now
            if last and slot in (None, 5):
                slot = 6
            elif not last and slot == 6:
                slot = None
            if slot == self.account.hive_slot:
                return
            if slot is not None and slot == before:
                self.log(f"This is hive {slot}, not {self.account.hive_slot}")
                self.account = replace(self.account, hive_slot=slot)
                self.claimed(slot)
                return
            before = slot or before
        self.log(f"Couldn't tell which hive this is, using hive {self.account.hive_slot}")

    # --- jobs: bugs, bosses, dispensers, memory match, planters -----------------------
    def do_jobs(self):
        """Each job at most once, then back to a field. Some bugs return as fast as we can walk
        round them, so without this limit we would never gather. Returns the field where we
        still are after a fight, if a quest needs its pollen."""
        went, extras = set(), 0 if self.farmed else self.EXTRAS
        rush = self.cfg["jobs"]["interrupt"]

        def extra(t):
            return t.job.kind == "plant" or t.job.group in ("collect", "memory", "event") \
                and t.job.key not in BOOSTS and t.job.key not in rush
        while True:
            work = field_work(self.quests, self.account, self.blocked)
            tasks = [t for t in self.board.due(self.account, self.quests, self.dark >= 3)
                     if (t.job.key, str(t.slot)) not in went and not (extra(t) and extras >= self.EXTRAS)
                     and (not self.busy() or t.job.key in rush or t.job.kind == "harvest")]
            if not tasks:
                return None
            task = tasks[0]
            if task.job.key not in rush:  # rather a fight in a field where we farm afterwards
                task = next((t for t in tasks if t.job.group == "bugs" and any(work[s[1]] for s in t.stops)), task)
            went.add((task.job.key, str(task.slot)))
            extras += extra(task)
            if here := self.do(task):
                return here

    def do(self, task):
        job = task.job
        if job.kind == "plant":
            count = self.game.slot_count(task.slot["slot"])
            self.board.search(task.slot, needed=count != 0 or str(task.slot["slot"]) not in self.board.searched)
            if count == 0:
                return self.look_for(task.slot)
        action = {"kill": self.kill, "vicious": self.kill, "press": self.press, "loot": self.loot,
                  "memory": self.memory, "plant": self.plant, "harvest": self.harvest,
                  "ants": self.ants}[job.kind]
        def useful(place):
            return job.group == "bugs" and not self.wish and \
                field_work(self.quests, self.account, self.blocked)[place]
        for kind, place in sorted(task.stops, key=lambda s: not useful(s[1])):
            self.status(job.label, place.title())
            self.show("job", place, f"{job.label}: {travel.title(place)}" if kind in ("gtf", "gtp") else job.label,
                      self.job_reason(job))
            result = "unreachable"
            try:
                cannon = self.go(self.kind_of(kind, place), place)
                result = action(job, place, task.slot)
                if cannon and result in ("no prompt", "didn't see it"):
                    self.no_cannon(self.kind_of(kind, place), place)
            except RouteError as e:
                self.log(f"{job.label}: {e}")
            said = f"ready in {result // 60} min" if isinstance(result, int) else result
            self.log(f"{job.label} ({place}): {said}")
            self.report_job(job, place, said)
            if isinstance(result, int):
                self.board.ready_at(job, result)
            elif result == "locked":
                self.log(f"{job.label} isn't unlocked yet. {job.note}")
                self.board.ready_at(job, 12 * HOUR)
            elif result == "enough":
                self.log(f"{job.label}: you have as many as you can hold, so it waits a few hours")
                self.board.ready_at(job, 4 * HOUR)
            elif job.group != "planters":
                each = place if job.group == "bugs" else None
                self.board.stamp(job, each, ok=result in ("killed", "used", "played")
                                 or result.startswith("died")
                                 or job.kind == "vicious")
            if useful(place) and result in ("killed", "not there"):
                return place
            if str(result).startswith("died"):
                self.after_dying()
            self.go_home(place if kind == "gtf" else None)
            self.convert()
            if job.kind == "vicious" and result == "killed":
                return

    def report_job(self, job, place, said):
        if said in ("killed", "used", "played", "placed", "harvested"):
            self.done[job.label] = self.done.get(job.label, 0) + 1
            if job.group in ("bosses", "memory", "planters"):  # the rest only in the report
                self.notify("jobs", f"{job.label}: {said}", place.title())
        elif said.startswith("died"):
            self.notify("trouble", f"{job.label}: {said}", place.title())

    def kind_of(self, kind, place):
        return "gtf" if kind == "gtp" and key_of(place) not in travel.DATA["routes"]["gtp"] else kind

    def look_for(self, slot):
        """The hotbar shows x0, so this planter may already stand somewhere. Look in one of the
        fields chosen for it on each trip, then leave it until the slot has one again."""
        n = slot["slot"]
        if str(n) in self.board.searched:
            return self.board.later(slot, 1800)
        looked = self.looked.setdefault(n, set())
        if not looked:
            self.log(f"No {slot['kind']} planter left in slot {n}, looking if one is already placed")
        taken = {p["field"] for p in self.board.planted.values()}
        for field in slot["fields"]:
            if key_of(field) in taken | looked or not travel.reachable(field, self.account):
                continue
            looked.add(key_of(field))
            self.show("job", field, f"Looking for a planter in {travel.title(field)}",
                      f"Slot {n} is empty, so it may be growing here.")
            result = False
            try:
                kind = self.kind_of("gtp", field)
                cannon = self.go(kind, field)
                result = self.game.press_e("harvest")
                if result is False and cannon:  # it may have landed beside the field
                    self.no_cannon(kind, field)
                    self.go_home(None)
                    self.go(kind, field)
                    result = self.game.press_e("harvest")
                if result is True:
                    if self.game.answer("No"):  # asked only when it isn't fully grown
                        result = 1200
                    else:
                        self.collect(8)
            except RouteError as e:
                self.log(f"Planter in {field}: {e}")
            self.go_home(None)
            self.convert()
            if result is True:
                self.log(f"Harvested a planter in {field}")
                return
            if result:
                self.log(f"Found the planter in {field}, still growing")
                return self.board.found(slot, field, result)
            return None  # the next field on the next trip
        looked.clear()
        self.log("Didn't find it. If you know where it is, choose the field on the Planters page")
        self.board.search(slot, needed=False)
        self.board.later(slot, 1800)

    def kill(self, job, place, _=None):
        """Fight whatever shows a health bar here, then pick up what it dropped. A boss counts as
        killed only when the game says so: its bar can also vanish because it's behind us."""
        boss = job.group == "bosses"
        g = Gatherer({**self.cfg["gather"], "leash_studs": 11.0}, self.cfg["priority"])
        game, start = self.game, self.clock()
        last, seen, checked, held = start, None, start, ()
        defeated, left = False, None

        def health():
            if left is not None:
                return f", it had {left:.0%} health left"
            return " after defeating one" if defeated else ""
        try:
            while True:
                image = game.frame()
                now = self.clock()
                if held:
                    g.moved(held, now - last, game.pace())
                last = now
                if boss and (bar := game.boss(image)):
                    seen, left = now, bar[2]
                elif game.monsters(image):
                    seen = now
                news = game.news(image)
                if not defeated and job.key in news:
                    defeated = True
                    if boss or seen is None:
                        seen = now  # maybe our bees were faster than us
                if "youdied" in news:
                    self.sprinkled = None
                    return "died" + health()
                if seen is None and now - start > (25 if job.kind == "vicious" else 12):
                    return "not there"
                if seen is not None and now - seen > 7 and (defeated or not boss):
                    return "killed"
                if seen is not None and now - seen > 15:
                    return "lost sight of it" + health()
                if now - start > job.limit:
                    return "took too long" + health()
                if now - checked > 2:
                    checked = now
                    if game.at_hive():
                        self.sprinkled = None
                        return "died" + health()
                game.swing(True)
                held = g.step(self.detector(image) if self.detector else [],
                              image.shape[1], image.shape[0])
                game.hold(held)
        finally:
            self.astray = g.pos
            game.release()

    def centre(self):
        """The walk home is measured from the middle of the field, so go there first."""
        g, game = self.gatherer, self.game
        bag = game.backpack()
        if bag is not None and bag < 1:
            return  # then we don't walk
        start = last = self.clock()
        held = ()
        try:
            while last - start < 6:
                g.look(game.frame())
                now = self.clock()
                if held:
                    g.moved(held, now - last, game.pace())
                last = now
                x, y = g.pos
                if x * x + y * y < 16:
                    return
                held = keys_for(-x, -y)
                game.hold(held)
        finally:
            game.hold(())

    def to_middle(self):
        """Back to where the fight in this field began."""
        x, y = self.astray
        for keys, studs in (("a" if x > 0 else "d", abs(x)), ("w" if y > 0 else "s", abs(y))):
            if studs > 3:
                self.game.hold({keys})
                self.game.travel(studs / 4)
                self.game.hold(())

    def press(self, job, place, _=None):
        done = self.game.press_e(*re.findall(r"[a-z]{4,}", job.label.lower()))
        if done is False and (saw := self.game.other_prompt()):
            self.log(f'{job.label}: left alone what says "{saw}"')
        if done is True and job.key in BOOSTS:
            field = self.game.boosted(BOOSTS[job.key])
            self.boosted = (field, self.clock() + 15 * MIN) if field else None
            self.log(f"Boosted {field}" if field else "Couldn't read which field was boosted")
        return {True: "used", False: "no prompt"}[done] if isinstance(done, bool) else done

    def loot(self, job, place, _=None):
        """Use it, then pick up what it drops around us."""
        if self.game.locked():
            return "locked"
        result = self.press(job, place)
        if result == "used":
            self.game.wait(3)
            self.collect(8)
        return result

    def ant_goals(self):
        """What the quests still want from the Ant Challenge."""
        return [o for q in self.quests if q.state is State.ACTIVE for o in q.objectives
                if o.target == "ants" and not o.done]

    def ants(self, job, place, _=None):
        """Play. For a quest, go on until it is done, as long as there are passes or tickets."""
        for _ in range(10):  # then the other jobs get a turn
            goals = self.ant_goals() if self.cfg["quests"]["ants"] else []
            before = {(o.what, o.need): o.have for o in goals}
            result = self.ant_try()
            if result != "played":
                return result
            if not goals:
                return "played"
            self.read_quests([q.giver for q in self.quests if q.state is State.ACTIVE])
            goals = self.ant_goals()
            if not goals and any(q.state is State.UNREADABLE for q in self.quests):
                self.log("Ant Challenge: couldn't read the quests, so it stops here for now")
                return 0
            if not goals:
                self.log("Ant Challenge: the quests are done with it")
                return "played"
            for o in goals:
                gain = o.have - before.get((o.what, o.need), o.have)
                if gain > 0:
                    self.log(f"Ant Challenge: {gain:,} {o.what} this time, "
                             f"about {-(-(o.need - o.have) // gain)} more tries")
            if self.cfg["quests"]["tickets"] - self.tickets < ants.PRICE:
                return "played"
            if not (self.game.at_hive() and self.game.face_hives()):  # it ends there, so that is quick
                self.respawn("ready for the next Ant Challenge")
            self.go("gtc", place)
        return 0

    def ant_try(self):
        """From the free dispenser. It ends at the hive, or here when there is no pass."""
        game = self.game
        free = game.press_e("antpass")  # seconds left when it isn't ready
        ants.walk(game, ("wd", 12), ("w", 4))
        if "need" in game.banner(game.frame()).lower():
            budget = self.cfg["quests"]["tickets"] - self.tickets if self.ant_goals() else 0
            paid = ants.buy(game, budget) if budget >= ants.PRICE else 0
            self.tickets += paid
            if not paid:  # come back for the next free one
                return free if free is not True and free else "no pass"
            self.log(f"Bought an Ant Pass for {paid} tickets ({self.tickets} so far)")
        # Staying alive matters more than any token in there.
        said = ants.play(game, self.detector, {k: min(v, 1.5) for k, v in self.cfg["priority"].items()})
        if said is None:
            return "no prompt"
        self.sprinkled = None  # we are at the hive now
        if not said["round"]:
            return "it didn't start"
        self.log(f"Ant Challenge: round {said['round']}, {said['score']} ants, "
                 f"at least {said['pollen']:,} pollen in {said['seconds']} s")
        return "played"

    def memory(self, job, place, _=None):
        if (said := self.press(job, place)) != "used":
            return said
        pairs = self.game.play_memory(20 if job.key in ("mm_extreme", "mm_winter") else 16)
        self.log(f"{job.label}: {pairs} pairs")
        return "played"

    def plant(self, job, place, slot):
        n = slot["slot"]
        before = self.game.slot_count(n)
        if before == 0:
            self.board.later(slot, 1800)
            return f"no {slot['kind']} planter left in slot {n}"
        self.game.tap(str(n))
        self.game.wait(1)
        self.game.answer("Yes")
        self.game.wait(1)
        after = self.game.slot_count(n)
        if before is not None and after is not None and after >= before:
            self.board.later(slot, 600)
            return "couldn't be placed here"
        self.board.placed(slot, place)
        return "placed"

    def harvest(self, job, place, slot):
        key = ("planter", slot["slot"])
        done = self.game.press_e("harvest")
        if not isinstance(done, bool):
            self.board.later(slot, done)
            return done
        if not done:
            self.board.misses[key] = self.board.misses.get(key, 0) + 1
            if self.board.misses[key] >= 2:  # it is gone, for example after a server change
                self.board.harvested(slot)
                self.board.misses[key] = 0
                return "it isn't here any more"
            self.board.later(slot, 300)
            return "didn't see it"
        if self.game.answer("No"):  # the game asks only when it isn't fully grown
            self.board.later(slot, 1200)
            return "still growing"
        self.board.misses[key] = 0
        self.board.harvested(slot)
        self.collect(8)
        return "harvested"

    def collect(self, seconds):
        """Pick up tokens around us for a moment."""
        g, start = Gatherer(self.cfg["gather"], self.cfg["priority"]), self.clock()
        last, held = start, ()
        try:
            while (now := self.clock()) - start < seconds:
                image = self.game.frame()
                if held:
                    g.moved(held, now - last, self.account.move_speed)
                last = now
                held = g.step(self.detector(image) if self.detector else [],
                              image.shape[1], image.shape[0])
                self.game.hold(held)
        finally:
            self.game.release()

    # --- getting home -----------------------------------------------------------------
    def go_home(self, field):
        if self.game.at_hive():
            return
        if field is None:
            return self.respawn("backpack is empty, this is the quickest way home")
        bag = self.game.backpack()
        if bag is not None and bag < 1:
            return self.respawn("the backpack is as good as empty, this is the quickest way home")
        self.status("Walking home", field)
        self.show("hive", "hive", "Heading home", "To turn the pollen into honey.")
        try:
            self.go("wf", field)
            if self.game.find_hive():
                return
            # A respawn would throw away all of the pollen, so try once more from here.
            self.log("The hive isn't here, trying to jump over the fence")
            travel.follow(travel.OVER_THE_FENCE, self.account, self.game)
            if self.game.find_hive():
                return
            why = "walked home but couldn't find the hive pad"
            self.slot_doubt = self.clock() - self.slot_at > self.SLOT_EVERY
        except RouteError as e:
            why = str(e)
        self.respawn(why)

    # --- farming ----------------------------------------------------------------------
    def default_field(self):
        plan = self.cfg["plan"]["fields"]
        usable = [f for f in plan if travel.reachable(f[0], self.account)
                  and key_of(f[0]) not in self.blocked]
        return usable[self.rotation % len(usable)] if usable else ["Sunflower", 15]

    SLOW = 0.6  # seconds a decision may take before the walking keys go up

    def farm(self, field, minutes):
        """Returns why we stopped: full / done / time / errands / interrupt / not_a_field / drifted
        / strayed."""
        g = Gatherer(self.cfg["gather"], self.cfg["priority"])
        plan, game = self.cfg["plan"], self.game
        sprinkler = self.cfg["sprinkler"]
        if sprinkler["kind"] != "none" and self.sprinkled != field:
            self.status("Placing sprinklers", field)
            game.sprinkle(sprinkler["kind"], sprinkler["slot"])
            self.sprinkled = field
        self.stayed = True  # not a second outside, so what we get here says how good the field is
        g.ground = Ground(game.frame())  # we stand in the middle now
        self.gatherer = g
        start = last = looked = seen = self.clock()
        passed = start  # when we last came by a planter
        crossed = float("-inf")  # when we last stepped back from a neighbouring field
        referee, asked = Referee(field), start + 6  # by then the messages of the last place are gone
        game.pollen_changed()
        rose = start
        questing = bool(field_work(self.quests, self.account, self.blocked)[field])
        held, full, gathered, hopped, rare_at, lost = (), 0, False, start, -9e9, []
        self.status("Gathering", field)
        self.farmed = True
        self.show("field", field, f"Farming {travel.title(field)}", self.why(field))
        game.let_go_after(self.SLOW)
        try:
            while True:
                image = game.frame()
                found = self.detector(image) if self.detector else []
                now = self.clock()
                g.moved(held, min(now - last, self.SLOW), game.pace() if held else 0)
                last = now
                if now - seen > 0.2:
                    seen = now
                    g.look(image)
                    if now - passed > 1 and (kind := game.planter_here()):
                        passed = now + 120
                        game.release()
                        self.pass_planter(kind, field)
                        last = rose = self.clock()
                        held = ()
                        continue
                game.swing(True)
                held = g.step(found, image.shape[1], image.shape[0])
                game.hold(held)
                if g.target and g.target.name == "rare" and now - rare_at > 5:
                    self.log("Going for a rare drop")
                    rare_at = now
                elif g.target and g.target.name == "rare":
                    rare_at = now
                self.drop_gum(field, now)
                if now - asked > 3:
                    asked = now
                    if other := referee.add(game.field_messages(image)):
                        self.strayed = other
                        way = travel.BACK.get((field, other))
                        if not way or now - crossed < 90:
                            return "strayed"
                        crossed, self.stayed = now, False
                        self.log(f"This is {travel.title(other)}, stepping back into {travel.title(field)}")
                        if not self.step_back(*way):
                            return "strayed"
                        g.came_back(tuple(way[0]))
                        referee.others, asked, held = [], self.clock() + 6, ()  # it keeps what it has seen
                        last = rose = self.clock()
                        continue
                    if game.died:
                        return "died"  # and are at the hive now
                bag, spent = game.backpack(), now - start
                if game.pollen_changed():
                    gathered, rose = gathered or now > start + 1, now
                    g.returning = False
                elif now - rose > 2 and ("youdied" in game.news(image) or game.at_hive()):
                    return "died"
                elif gathered and now - rose > self.RETRACE_AFTER:
                    if not g.returning:
                        self.stayed = False
                        self.log(f"{field}: no pollen, going back the way we came")
                        g.returning = True
                        lost = [t for t in lost if now - t < 120] + [now]
                        if len(lost) >= 3:  # we fell off something and can't get up again
                            return "drifted"
                    if now - hopped > 1:  # there may be a ledge on the way
                        hopped = now
                        game.tap("space")
                full = full + 1 if bag is not None and bag >= plan["max_backpack"] else 0
                if full >= 3:  # one odd frame is not a full backpack
                    return "full"
                if bag is None and spent > plan["max_minutes_without_convert"] * 60:
                    return "full"
                if now - looked > 3:
                    looked = now
                    self.use_hotbar(now)
                    dark = game.night(image)
                    if dark is not None:
                        self.dark = min(self.dark + 1, 5) if dark else max(self.dark - 1, 0)
                    self.tell({"haste": game.haste(), "backpack": bag, "night": self.dark >= 3})
                    if self.cfg["mode"]["kind"] == "alt" and self.alt_field() != field:
                        return "time"  # the main account moved
                    if gathered and (due := self.board.due(self.account, self.quests, self.dark >= 3,
                                                           interrupting=True)):
                        self.log(f"Going home early for: {due[0].job.label}")
                        return "interrupt"
                    if spent > self.STAY and (any(q.state is State.COMPLETE and self.givers.wants(q, now)
                                                  for q in self.quests)
                                              or self.board.due(self.account, self.quests, self.dark >= 3)):
                        return "errands"
                if now - rose > self.IDLE_LIMIT and bag is not None:
                    return "drifted" if gathered else "not_a_field"
                if questing and self.quests_due(field, start):
                    game.release()
                    held = ()
                    counted, since = self.quests, max(self.quests_at or 0, start)
                    self.read_quests([q.giver for q in self.quests if q.state is State.ACTIVE])
                    if self.stayed:
                        self.count_pollen(field, counted, self.quests_at - since)
                    last = rose = self.clock()
                    if game.at_hive():
                        return "died"  # while we stood still and read
                    if any(q.state is State.UNREADABLE for q in self.quests):
                        continue  # don't abandon a field because of a bad reading
                    if not field_work(self.quests, self.account, self.blocked)[field]:
                        return "done"
                    if field != self.wish and (pace := self.pace()) and not field_work(
                            worth_it(self.quests, self.account, self.blocked, pace), self.account, self.blocked)[field]:
                        self.log(f"{field}: these goals would take hours here, so others go first")
                        return "done"
                if not questing and self.field_time + spent > minutes * 60:
                    return "time"
        finally:
            game.let_go_after(None)
            game.release()
            if not questing:
                self.field_time += self.clock() - start
            if gathered and self.clock() - start > 90:  # the bees fought the bugs here too
                for job in JOBS.values():
                    if job.group == "bugs" and ("gtf", field) in job.stops:
                        self.board.stamp(job, field)

    def step_back(self, way, tiles=None):
        """Out of a neighbouring field into our own. False if we can't tell that we got there."""
        game = self.game
        try:
            if tiles:
                game.hold(set(way))
                game.travel(tiles)
                return True
            for aside, tiles in (("", 0), ("d", 5), ("a", 10), ("a", 5)):  # round a planter
                if aside:
                    game.hold({aside})
                    game.travel(tiles)
                game.hold({"w"})
                gone, last = 0.0, self.clock()
                while gone < 16:  # tiles
                    if path_is_behind(game.frame()):
                        game.travel(4)
                        return True
                    now = self.clock()
                    gone, last = gone + (now - last) * game.pace() / 4, now
            return False
        finally:
            game.hold(())

    def pass_planter(self, kind, field):
        """While farming we came by one of our own planters. Only its owner gets the prompt."""
        slot = next((s for s in self.cfg["planters"]["slots"] if s["kind"].lower() == kind), None)
        if not self.cfg["planters"]["on"] or not slot or self.game.press_e("harvest", seek=False) is not True:
            return
        if self.game.answer("No"):  # asked only when it isn't fully grown
            if str(slot["slot"]) not in self.board.planted:
                self.log(f"Found the {slot['kind']} planter in {field}, still growing")
                self.board.found(slot, field, 1200)
            return
        self.log(f"Harvested the {slot['kind']} planter in {field}")
        self.board.harvested(slot)
        self.done["Harvest planter"] = self.done.get("Harvest planter", 0) + 1

    def use_hotbar(self, now):
        for use in self.cfg["hotbar"]["uses"]:
            slot = use["slot"]
            if now - self.used.get(slot, -1e9) > use["minutes"] * 60:
                self.used[slot] = now
                self.game.tap(str(slot))

    def quests_due(self, field=None, since=0.0):
        """In a field, where we are `since` then: sooner if one of its goals needs less time than
        that. Reading means standing still, so not right after we came: a bug could be waiting."""
        every = self.cfg["quests"]["check_minutes"] * 60
        if field and (pace := self.pace()):
            left = [m for q in self.quests if q.state is State.ACTIVE for o in q.objectives
                    if not o.done and o.target != "any" and (m := minutes_left(o, field, pace)) is not None]
            soon = min([max(40, m * 66) for m in left], default=every)  # a bit later than expected
            if soon < every and self.quests_at is not None:
                return self.clock() - max(self.quests_at, since) > soon
        return self.quests_at is None or self.clock() - self.quests_at > every

    def convert(self):
        self.make_honey()
        self.hatch()
        if self.slot_doubt:  # the bag is empty now, so checking loses nothing
            self.check_slot()

    # --- hive colour ------------------------------------------------------------------
    def read_hive(self):
        self.status("Reading your hive", "")
        self.hive_at = self.clock()
        bees = self.game.read_hive(self.account.bees)
        if bees is None:
            self.log("Couldn't open the hive view, so the bees weren't read")
            return False
        self.bees_list = bees
        self.hived(list(bees))
        unread = sum(b.name == "?" for b in bees)
        self.log(f"Read {len(bees) - unread} of {len(bees)} bees"
                 + (f"; the other {unread} won't be touched" if unread else ""))
        return True

    def hatch(self):
        """Use Royal Jelly on the bee that fits the chosen colour least. This can't be undone, so
        whatever isn't exactly as expected ends it for this session."""
        h = self.cfg["hive"]
        if not h["hatch"] or not self.hatching or not self.game.at_hive():
            return
        if self.hive_at is not None and self.clock() - self.hive_at < h["every_minutes"] * 60:
            return
        if not self.read_hive():
            return
        goal = hive.Goal(h["color"], h["share"], h["min_rarity"])
        for used in range(h["jelly"]):
            i = hive.next_slot(self.bees_list, goal, 1)
            if i is None:
                self.log("The hive has the colour you chose, or no bee is safe to replace")
                self.hatching = False
                return
            old = self.bees_list[i]
            self.status("Hatching", f"{old.name} Bee")
            new = self.game.reroll(i, old)
            if isinstance(new, str) or new.name == "?":
                self.hatching = False
                why = new if isinstance(new, str) else "couldn't read the new bee"
                self.log(f"Hatching stopped for this session: {why}")
                self.notify("trouble", "Hatching stopped", why)
                return
            self.bees_list[i] = new
            self.hived(list(self.bees_list))
            self.done["Royal Jelly"] = self.done.get("Royal Jelly", 0) + 1
            self.log(f"{old.name} became {'gifted ' if new.gifted else ''}{new.name}")
            if new.gifted or hive.protected(new):
                self.notify("jobs", f"New bee: {'gifted ' if new.gifted else ''}{new.name}", f"was {old.name}")

    def make_honey(self):
        self.status("Converting", "")
        if self.game.leave_trade():
            self.log("Someone asked for a trade, so I pressed Cancel")
        if self.game.bag_done():
            return
        self.game.tap("e")
        start = self.clock()
        alone, tries = 0, 0  # seconds without any prompt: then we aren't standing on the pad
        while self.clock() - start < 300:
            self.game.wait(1)
            if self.game.bag_done():
                return
            alone = 0 if self.game.has_prompt() else alone + 1
            if alone >= 4:
                alone, tries = 0, tries + 1
                self.log("Slid off the hive pad, stepping back on")
                if tries > 2 or not self.game.on_pad():
                    self.respawn("couldn't get back on the hive pad")
                if self.game.bag_done():
                    return
                self.game.tap("e")
        self.log("Still making honey after 5 minutes, carrying on")

    def cycle(self, current=None):
        """One trip. Returns the field to come back to, or None to choose again."""
        self.use_stats()
        if self.stats_due():
            self.measure()
        alt = self.cfg["mode"]["kind"] == "alt"
        if alt:
            self.quests = []
        elif current is None or self.quests_due():
            self.read_quests()
            if field_work(self.quests, self.account, self.blocked)[current]:
                pass  # still useful here: finish this field before visiting anyone
            else:
                current = None
        if any(q.state is State.COMPLETE and self.givers.wants(q, self.clock()) for q in self.quests):
            current = None  # we are at the hive with an empty backpack: the best moment to hand it in
        self.trip = self.clock()
        for f in [f for f, until in self.resting.items() if self.trip > until]:
            del self.resting[f]
            self.blocked.discard(f)
        self.mind_mondo()
        if current is None and not alt:
            self.visit_givers()
            self.visit_for_event()
        here = self.do_jobs()
        minutes = self.default_field()[1]
        field = here or self.next_field(current)
        if alt:
            field = self.alt_field()
        elif self.cfg["mode"]["announce"]:
            self.notify("field", f"Field: {field}")
        ended, cannon = "not_a_field", False
        try:
            if here:
                self.log(f"Staying in {field}, a quest needs its pollen")
                self.to_middle()
            else:
                self.status("Travelling", field)
                self.show("field", field, f"Going to {travel.title(field)}", self.why(field))
                cannon = self.go("gtf", field)
            self.wish = None if self.wish == field else self.wish
            before, began = self.game.honey(), self.clock()
            ended = self.farm(field, minutes)
        except RouteError as e:
            self.log(str(e))
            cannon = ("gtf", field) in self.avoid  # already told; give walking its two tries
        self.log(f"{field}: {ended}")
        if ended == "not_a_field" and cannon:
            if ("gtf", field) not in self.avoid:
                self.no_cannon("gtf", field)
                self.go_home(None)
                return None
        if ended == "not_a_field":
            self.fails[field] = self.fails.get(field, 0) + 1
            if self.fails[field] >= self.MAX_FAILS:
                self.blocked.add(field)
                self.log(f"Skipping {field} for this session: couldn't reach it twice")
            self.go_home(None)
            return None
        self.fails.pop(field, None)
        if ended == "strayed":
            self.log(f"The game says this is {travel.title(self.strayed)}, so I walk home from there")
            self.sprinkled = None
            self.go_home(self.strayed)
            self.convert()
            # Without a way back it is a ledge that we fall off, and that costs a whole trip.
            ledge = (field, self.strayed) not in travel.BACK
            return None if ledge and self.give_rest(field) else field
        if ended == "died":
            self.after_dying()
            self.convert()
            self.count_honey(field, before, self.clock() - began)  # so it learns how poor it is there
            return None if self.give_rest(field) else field
        if ended == "drifted":  # the walk home starts in the field, so it can't work from here
            self.respawn("no pollen for a while, so we must have left the field")
            self.sprinkled = None
            return None if self.give_rest(field) else field
        self.centre()
        self.go_home(field)
        self.convert()
        self.count_honey(field, before, self.clock() - began)
        if ended == "time":
            self.rotation += 1
            self.field_time = 0.0
        return field if ended in ("full", "interrupt") else None

    def after_dying(self):
        """The game puts us at our hive, but with the camera close by and turned any way."""
        self.sprinkled = None
        for _ in range(10):
            if self.game.at_hive():
                break
            self.game.wait(1)
        if not (self.game.at_hive() and self.game.face_hives()):
            self.respawn("we died")

    def mind_mondo(self):
        """Mondo Chick comes to Mountain Top at every full hour and knocks us out. Stay away from ten
        minutes before until twenty minutes after, unless you want to be there."""
        top, minute = "mountaintop", self.board.now() % HOUR / MIN
        wanted = self.wish == top or key_of(self.default_field()[0]) == top or "mondo" in self.cfg["jobs"]["on"]
        if 20 <= minute < 50 or wanted or top in self.blocked:
            return
        self.blocked.add(top)
        self.resting[top] = self.clock() + (20 - minute) % 60 * MIN

    def give_rest(self, field):
        """Dying or getting lost twice in half an hour: something there is too strong for us, like
        the Stump Snail. True if the field is left alone for a while."""
        now = self.clock()
        self.trouble[field] = [t for t in self.trouble.get(field, []) if now - t < 1800] + [now]
        if len(self.trouble[field]) < 2:
            return False
        self.trouble.pop(field)
        self.blocked.add(field)
        self.resting[field] = now + self.REST
        self.log(f"Leaving {travel.title(field)} alone for an hour, it went wrong there twice")
        return True

    def count_honey(self, field, before, seconds):
        """From arriving in the field until the last pollen is honey. The bees make some on the way."""
        after = self.game.honey()
        if before is None or after is None or seconds < 60 or not 0 <= after - before < 1e11:
            return
        if self.stayed:
            self.board.earn(field, after - before, seconds)
        self.log(f"{travel.title(field)}: {short(after - before)} honey in {seconds / 60:.0f} min, "
                 f"{short((after - before) / seconds * 60)} a minute")

    def count_pollen(self, field, before, seconds):
        """How much a goal for this very field grew since the last look at it in this field."""
        old = {(q.giver, q.title, o.target): o.have for q in before for o in q.objectives if o.need}
        grown = [o.have - old[q.giver, q.title, o.target] for q in self.quests for o in q.objectives
                 if o.action == "collect" and o.target == field and not o.done and o.need
                 and (q.giver, q.title, o.target) in old]
        if seconds >= 60 and grown and 0 <= max(grown) < 1e9:
            self.board.gather(field, max(grown), seconds)

    def pace(self):
        return self.board.pace() if self.cfg["quests"]["smart"] else {}

    def why(self, field):
        if field == self.wish:
            return "You picked this field."
        pace = self.pace()
        return reason(worth_it(self.quests, self.account, self.blocked, pace) if pace else self.quests, field)

    def next_field(self, current):
        """The field you picked, then one that was just boosted if a quest needs it."""
        if self.wish and self.wish not in self.blocked and travel.reachable(self.wish, self.account):
            return self.wish
        if self.boosted and self.clock() > self.boosted[1] - 5 * MIN:  # else it ends soon after we come
            self.boosted = None
        if current is None and self.boosted and self.boosted[0] not in self.blocked:
            if field_work(self.quests, self.account, self.blocked)[self.boosted[0]]:
                return self.boosted[0]
        return next_field(self.quests, self.account, current, self.default_field()[0], self.blocked,
                          self.cfg["quests"]["givers"], self.pace())

    # --- alt accounts and other servers -----------------------------------------------
    def alt_field(self):
        """Where the main account is, or our own field if it is silent or too hard to reach."""
        for f in (self.leader(), self.cfg["mode"]["fallback"]):
            if f and key_of(f) in FIELD_BEES and travel.reachable(key_of(f), self.account) \
                    and key_of(f) not in self.blocked:
                return key_of(f)
        return "sunflower"

    def hop(self, job):
        """Look for a boss in other public servers. Afterwards we farm where we end up."""
        seen, limit = self.hop_seen, self.cfg["mode"]["servers"]
        self.log(f"Looking for {job.label} in up to {limit} servers")
        servers = []
        for n in range(limit):
            if job.first_minutes and self.board.now() % HOUR > job.first_minutes * MIN:
                break
            servers = servers or others(seen)  # asking each time is too often for Roblox
            # Without the list (Roblox limits how often it may be asked) any public server will do.
            instance = servers.pop() if servers else None
            seen.add(instance)
            self.status("Changing server", f"{n + 1} of {limit}")
            self.sprinkled = None
            if not self.game.rejoin(instance=instance, log=self.log):
                raise Lost("Couldn't join another server")
            if job.night and self.game.night_at_spawn() is not True:
                continue
            self.start_at_hive()
            self.log(f"Server {n + 1}: " + ("it's night here" if job.night else "searching"))
            stops = tuple(s for s in job.stops if travel.reachable(s[1], self.account))
            self.do(Task(job, stops))
        self.hop_at = self.clock()
        if len(seen) > 300:
            seen.clear()
        self.start_at_hive()

    def hop_due(self):
        """The boss to go hopping for now, or None. Half an hour of farming in between."""
        job = JOBS.get(HOPS.get(self.cfg["mode"]["kind"]))
        if job is None or self.account.bees < job.bees or self.clock() - self.hop_at < 30 * MIN:
            return None
        if job.first_minutes and self.board.now() % HOUR > (job.first_minutes - 4) * MIN:
            return None
        return job

    def recover(self, why):
        """After a disconnect: join again. Nothing in the old server counts any more."""
        server = self.cfg["server"]
        self.game.release()
        if not server["reconnect"]:
            raise RuntimeError(f"{why}. Reconnecting is switched off.")
        self.log(f"{why}, joining again")
        self.notify("trouble", why, "Joining again")
        self.status("Reconnecting", why)
        start = self.clock()
        if not self.game.rejoin(server["private"], log=self.log):
            raise RuntimeError(f"{why}, and joining again didn't work")
        self.sprinkled, self.dark, self.slot_doubt = None, 0, False
        self.log(f"Back in the game after {self.clock() - start:.0f} seconds")
        self.notify("trouble", "Back in the game")

    def run(self):
        started, quick = False, 0
        try:
            if not self.game.present():
                self.recover("Bee Swarm isn't open")
            while True:
                began = self.clock()
                try:
                    certain = self.start_at_hive()
                    self.convert()
                    if not started:
                        self.measure(everything=True)
                        started = True
                    if not certain:
                        self.check_slot()
                    current = None
                    while True:
                        if job := self.hop_due():
                            self.hop(job)
                        current = self.cycle(current)
                except Lost as e:
                    # Kicked again and again, for example because the account plays elsewhere.
                    quick = quick + 1 if self.clock() - began < 180 else 0
                    if quick >= 5:
                        raise RuntimeError(f"{e} five times in a row, so I stopped trying")
                    self.recover(str(e))
                except (ArithmeticError, LookupError, TypeError, ValueError, AttributeError) as e:
                    # A mistake in this program. It must not end a whole night, but three in ten
                    # minutes means that something is really broken.
                    now = self.clock()
                    self.slips = [t for t in self.slips if now - t < 600] + [now]
                    where = traceback.extract_tb(e.__traceback__)[-1]
                    self.log(f"Mistake in HoneyLoop: {type(e).__name__}: {e} ({where.name}, line {where.lineno})")
                    if len(self.slips) >= 3:
                        raise
                    self.game.release()
                    self.respawn("starting again from the hive after a mistake")
        finally:
            self.game.release()
