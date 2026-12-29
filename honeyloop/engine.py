"""The routine: do what is due -> read quests -> farm a field properly -> WALK home -> convert.

Respawning throws away pollen, so it is only allowed when we are lost or carrying nothing.
"""
import time
from dataclasses import replace

from . import ants, hive, travel
from .jobs import HOPS, HOUR, JOBS, MIN, Board, Task
from .policy import Gatherer
from .quests import GiverPolicy, State, field_work, next_field
from .server import Lost, others
from .stats import Watch
from .travel import FIELD_BEES, Account, RouteError, key_of


class Engine:
    IDLE_LIMIT = 25         # seconds without the pollen number changing = not in the field
    RETRACE_AFTER = 5       # seconds without it changing = go back the way we came
    MAX_FAILS = 2           # then skip that field for the rest of the session
    BEES_EVERY = 1800       # seconds between looks at the number of bees
    SLOT_EVERY = 600        # a missed hive makes us check its number again, at most this often

    def __init__(self, game, cfg, detector=None, log=print, status=lambda *_: None,
                 clock=time.perf_counter, claimed=lambda slot: None, stats=lambda values: None,
                 board=None, notify=lambda kind, title, text='': None, leader=lambda: None,
                 hived=lambda bees: None):
        self.game, self.cfg, self.detector = game, cfg, detector
        self.log, self.status, self.clock, self.claimed = log, status, clock, claimed
        a = cfg["account"]
        self.account = Account(a["bees"], a["hive_slot"], a["move_speed"], a["red_cannon"])
        self.watch = Watch(move_speed=a["move_speed"], bees=a["bees"])
        self.tell, self.shown, self.notify = stats, {}, notify
        self.leader, self.hived = leader, hived  # an alt's field, and what the hive holds
        self.bees_list, self.hive_at, self.hatching = None, None, True
        self.hop_at, self.hop_seen = float("-inf"), set()
        self.done = {}  # job -> how often, for the reports
        self.tickets = 0  # spent on Ant Passes
        self.board = board or Board(cfg)
        self.measured_at = self.bees_at = None
        self.dark, self.sprinkled, self.used = 0, None, {}
        self.slot_doubt, self.slot_at = False, float("-inf")
        self.givers, self.fails, self.blocked = GiverPolicy(), {}, set()
        self.quests, self.rotation, self.respawns = [], 0, 0
        self.quests_at, self.field_time = None, 0.0

    # --- quests -----------------------------------------------------------------------
    def read_quests(self, names=None):
        """With `names`, only those are looked up (faster) and the others stay as they were."""
        names = names or self.cfg["quests"]["givers"]
        order = self.cfg["quests"]["givers"]
        kept = [q for q in self.quests if q.giver not in names and q.giver in order]
        self.quests = sorted(kept + (self.game.read_quests(names) if names else []),
                             key=lambda q: order.index(q.giver) if q.giver in order else 99)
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
            now = next((x for x in self.quests if x.giver == q.giver), None)
            if q.state is State.COMPLETE and now and now.state in (State.ACTIVE, State.MISSING):
                self.notify("quests", f"Quest handed in: {q.title}",
                            f"New quest: {now.title}" if now.state is State.ACTIVE else "")

    # --- moving -----------------------------------------------------------------------
    def respawn(self, why):
        self.log(f"Respawning: {why}")
        self.respawns += 1
        self.sprinkled = None  # the game takes them away
        for _ in range(3):
            if self.game.respawn():
                return
        raise RuntimeError("Couldn't find the hive after 3 respawns. Check the hive slot setting.")

    def start_at_hive(self):
        """Claims a hive if we have none. Never respawns before trying that.
        Returns True if the hive number is certain, because we just claimed it."""
        if self.game.at_hive():
            return False
        self.status("Choosing a hive", "")
        skip = set()
        for _ in range(4):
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
        raise RuntimeError("Couldn't get a hive. Stand at your hive, or rejoin, and start again.")

    # --- your stats ---------------------------------------------------------------------
    def measure(self, everything=False):
        """Read the stats at the hive. A changed value is used only after two equal readings."""
        auto, now = self.cfg["auto"], self.clock()
        self.measured_at = now
        readings = []
        self.status("Reading your stats", "")
        if auto["move_speed"] or everything:
            readings += self.game.read_stats(everything)
        if auto["bees"] and (self.bees_at is None or now - self.bees_at > self.BEES_EVERY):
            readings += self.game.read_bees()
            self.bees_at = now
        verdict = {}
        for reading in readings:
            self.shown.update(reading)
            for name in ("move_speed", "bees"):
                if name in reading and auto[name]:
                    old = self.watch.values[name]
                    verdict[name] = self.watch.see(name, reading[name])
                    if verdict[name] == "changed":
                        self.measured_at = None  # may be a short boost: look again next trip
                        self.log(f"{name.replace('_', ' ').capitalize()} is now {reading[name]:g} "
                                 f"(was {old:g}), read twice")
        for name, v in verdict.items():
            if v == "again":
                self.log(f"Two readings of {name.replace('_', ' ')} didn't agree, keeping "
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
        self.account = replace(self.account, move_speed=v["move_speed"], bees=int(v["bees"]),
                               red_cannon=a["red_cannon"],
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
        round them, so without this limit we would never gather."""
        went = set()
        while True:
            task = next((t for t in self.board.due(self.account, self.quests, self.dark >= 3)
                         if (t.job.key, str(t.slot)) not in went), None)
            if task is None:
                return
            went.add((task.job.key, str(task.slot)))
            self.do(task)

    def do(self, task):
        job = task.job
        action = {"kill": self.kill, "vicious": self.kill, "press": self.press,
                  "memory": self.memory, "plant": self.plant, "harvest": self.harvest,
                  "ants": self.ants}[job.kind]
        for kind, place in task.stops:
            self.status(job.label, place.title())
            result = "unreachable"
            try:
                travel.follow(self.route(kind, place), self.account, self.game)
                result = action(job, place, task.slot)
            except RouteError as e:
                self.log(f"{job.label}: {e}")
            said = f"ready in {result // 60} min" if isinstance(result, int) else result
            self.log(f"{job.label} ({place}): {said}")
            self.report_job(job, place, said)
            if isinstance(result, int):
                self.board.ready_at(job, result)
            elif job.group != "planters":
                each = place if job.group == "bugs" else None
                self.board.stamp(job, each, ok=result in ("killed", "used", "played")
                                 or result.startswith("died")
                                 or job.kind == "vicious")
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

    def route(self, kind, place):
        if kind == "gtp" and key_of(place) not in travel.DATA["routes"]["gtp"]:
            kind = "gtf"
        return travel.plan(kind, place, self.account)

    def kill(self, job, place, _=None):
        """Fight whatever shows a health bar here, then pick up what it dropped. A boss counts as
        killed only when the game says so: its bar can also vanish because it's behind us."""
        boss = job.group == "bosses"
        g = Gatherer({**self.cfg["gather"], "leash_studs": 11.0}, self.cfg["priority"])
        game, start = self.game, self.clock()
        last, seen, checked, held = start, None, start, ()
        defeated, left = False, None

        def health():
            return "" if left is None else f", it had {left:.0%} health left"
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
                news = game.news(image) if boss or seen is None else ""
                if "youdied" in news:
                    self.sprinkled = None
                    return "died" + health()
                if not defeated and job.key in news:
                    seen, defeated = now, True  # maybe our bees were faster than us
                if seen is None and now - start > (25 if job.kind == "vicious" else 10):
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
            game.release()

    def press(self, job, place, _=None):
        done = self.game.press_e()
        return {True: "used", False: "no prompt"}[done] if isinstance(done, bool) else done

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
            travel.follow(self.route("gtc", place), self.account, self.game)
        return 0

    def ant_try(self):
        """From the free dispenser. It ends at the hive, or here when there is no pass."""
        game = self.game
        free = game.press_e()  # seconds left when it isn't ready
        ants.walk(game, ("wd", 12), ("w", 4))
        if "need" in game.banner(game.frame()).lower():
            budget = self.cfg["quests"]["tickets"] - self.tickets if self.ant_goals() else 0
            paid = ants.buy(game, budget) if budget >= ants.PRICE else 0
            self.tickets += paid
            if not paid:  # come back for the next free one
                return free if free is not True and free else "no pass"
            self.log(f"Bought an Ant Pass for {paid} tickets ({self.tickets} so far)")
        said = ants.play(game, self.detector, self.cfg["priority"])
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
        done = self.game.press_e()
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
        self.status("Walking home", field)
        try:
            travel.follow(travel.plan("wf", field, self.account), self.account, self.game)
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

    def farm(self, field, minutes):
        """Returns why we stopped: full / done / time / interrupt / not_a_field / drifted."""
        g = Gatherer(self.cfg["gather"], self.cfg["priority"])
        plan, game = self.cfg["plan"], self.game
        sprinkler = self.cfg["sprinkler"]
        if sprinkler["kind"] != "none" and self.sprinkled != field:
            self.status("Placing sprinklers", field)
            game.sprinkle(sprinkler["kind"], sprinkler["slot"])
            self.sprinkled = field
        start = last = looked = self.clock()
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
                    g.moved(held, now - last, game.pace())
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
            if gathered and self.clock() - start > 90:  # the bees fought the bugs here too
                for job in JOBS.values():
                    if job.group == "bugs" and ("gtf", field) in job.stops:
                        self.board.stamp(job, field)

    def use_hotbar(self, now):
        for use in self.cfg["hotbar"]["uses"]:
            slot = use["slot"]
            if now - self.used.get(slot, -1e9) > use["minutes"] * 60:
                self.used[slot] = now
                self.game.tap(str(slot))

    def quests_due(self):
        every = self.cfg["quests"]["check_minutes"] * 60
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
        if current is None and not alt:
            self.visit_givers()
        self.do_jobs()
        name, minutes = self.default_field()
        field = next_field(self.quests, self.account, current, name, self.blocked,
                           self.cfg["quests"]["givers"])
        if alt:
            field = self.alt_field()
        elif self.cfg["mode"]["announce"]:
            self.notify("field", f"Field: {field}")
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
        return field if reason in ("full", "interrupt") else None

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
        finally:
            self.game.release()
