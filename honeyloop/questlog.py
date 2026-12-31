"""Read the quest log as text. Works for any quest giver, at any stage of progress."""
import difflib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .jobs import MOBS
from .quests import GIVERS, Objective, Quest, State
from .travel import FIELD_BEES

WIDTH = 310  # the text column of the quest menu, in pixels
_NUM = r"[\doO][\doO.,\s]*"
_PROGRESS = re.compile(rf"({_NUM})/[\s/]*({_NUM})$")
_PERCENT = re.compile(r"\(\s*([\doO.]+)\s*%\s*\)$")
_DONE = re.compile(r"complete[!l1i.]*(\s*talk\s*to.*)?$", re.I)  # "Complete! Talk to Black Bear."


@dataclass(frozen=True)
class Line:
    text: str
    top: int
    bottom: int


class Reader:
    """OCR that runs on this computer; nothing is uploaded. Reading a page takes over a second,
    so `later` reads up to three pages at once while the caller goes on scrolling."""
    WORKERS = 3

    def __init__(self):
        self.pool = ThreadPoolExecutor(self.WORKERS)
        self.own = threading.local()  # each thread has its own reader: they can't be shared

    def _find(self, image):
        if not hasattr(self.own, "ocr"):
            from rapidocr_onnxruntime import RapidOCR
            self.own.ocr = RapidOCR(intra_op_num_threads=4, det_limit_type="max", det_limit_side_len=960)
        return self.own.ocr(image)

    def ocr(self, image):
        """The raw result, with where each text is."""
        return self.pool.submit(self._find, image).result()

    def read(self, image):
        found, _ = self._find(image)
        return in_order((t, box[0][0], box[0][1], box[2][1]) for box, t, _ in found or [])

    def later(self, image):
        return self.pool.submit(self.read, image)

    def __call__(self, image):
        return self.later(image).result()


def in_order(pieces):
    """(text, left, top, bottom) of every piece, as a list of Lines from top to bottom. One line of
    text can be found in pieces of slightly different heights; those go from left to right."""
    rows = []
    for p in sorted(pieces, key=lambda p: p[2] + p[3]):
        middle = (p[2] + p[3]) / 2
        if rows and middle < rows[-1][0][3] - (rows[-1][0][3] - rows[-1][0][2]) * .25:
            rows[-1].append(p)
        else:
            rows.append([p])
    return [Line(t, int(top), int(bottom)) for row in rows
            for t, _, top, bottom in sorted(row, key=lambda p: p[1])]


def number(text):
    return int(re.sub(r"\D", "", re.sub("[oO]", "0", text)) or 0)


def fields_in(texts):
    """[(message, field)] for lines such as "+891 Honey (from Pine Tree Forest)". The f of "from"
    is often read as a t."""
    out = []
    for t in texts:
        flat = re.sub(r"\W", "", t.lower())
        m = re.search(r"[ft]rom(.+)$", flat)
        field = m and next((f for f in FIELD_BEES if re.match(f + r"(field|fiet|patch|forest|top)", m[1])
                            or f in ("blueflower", "pinetree", "mountaintop") and m[1].startswith(f)), None)
        if field:
            out.append((flat, field))
    return out


class Referee:
    """The game's messages say in which field we really are. One message can come from a token at
    the border, so only two different ones, with none from our own field between them, count."""

    def __init__(self, field):
        self.field, self.seen, self.others = field, set(), []

    def add(self, messages):
        """Returns the other field we strayed into, or None."""
        for text, field in messages:
            if text in self.seen:  # it stays on the screen for some seconds
                continue
            self.seen.add(text)
            if field == self.field:
                self.others = []
            else:
                self.others = [f for f in self.others if f == field] + [field]
        return self.others[0] if len(self.others) >= 2 else None


def honey(texts):
    """The amount from the honey counter, "Honey 4,157,977,064 (+414/sec)", or None."""
    for t in texts:
        if re.fullmatch(r"\d{1,3}(?:[,.]\d{3})*", t.strip()):
            return number(t)
    return None


def blocks(lines):
    """Join the one to three lines that share a box. Boxes are at least 25 px apart."""
    out = []
    for l in lines:
        if out and l.top - out[-1].bottom < 8:
            out[-1] = Line(f"{out[-1].text} {l.text}", out[-1].top, l.bottom)
        else:
            out.append(l)
    return out


def field_called(place):
    """"strawberryfield" -> "strawberry", also when a letter was missed ("strawberrfield")."""
    exact = next((f for f in FIELD_BEES if place.startswith(f)), None)
    name = re.sub("(field|forest|patch)$", "", place)
    return exact or next(iter(difflib.get_close_matches(name, FIELD_BEES, 1, 0.85)), None)


def objective(text):
    """An Objective, or None when the text doesn't end in progress (so it is a title)."""
    done = _DONE.search(text)
    progress = _PROGRESS.search(text)
    if not done and not progress:
        percent = _PERCENT.search(text)
        if percent:
            return Objective("other", text[:percent.start()].strip(), number(percent[1]) >= 100,
                             number(percent[1]), 100)
        return None
    finished = bool(done) or number(progress[1]) >= number(progress[2]) > 0
    count = (number(progress[1]), number(progress[2])) if progress else (0, 0)
    body = re.sub(r"[^a-z]", "", text[:(done or progress).start()].lower().replace("0", "o"))
    m = re.search(r"pollen(?:\w?from\w{0,2}?the(\w+))?$", body)  # "fromt the" happens
    field_of_ants = m and m[1] and re.match("a[nm]?[tl]?f[il1]*e[il1]*d$", m[1])
    if re.match(r"(defeat|kill)o*(army|flying|fire|giant)?ants?$", body) or field_of_ants:
        return Objective("kill", "ants", finished, *count,  # both are done in the Ant Challenge
                         "pollen" if m else re.sub("^(defeat|kill)o*", "", body))
    if re.match("(defeat|kill)", body):
        mob = next((job for words, job in MOBS.items() if words in body), None)
        # "Defeat 100 ants" and the like: we know it is a fight, but not one we can do.
        return Objective("kill" if mob else "other", mob or body, finished, *count)
    # In "Goo. 0/6" the two o's can be taken for zeros of the number.
    goo = re.search(r"^collecto*go*(?:from(?:the)?(\w+))?$", body)
    if goo:
        place = goo[1] or ""
        color = next((c for c in ("red", "blue", "white") if place == f"{c}flowers"), None)
        field = field_called(place)
        return Objective("goo", color or field or ("any" if not place else place), finished, *count, "goo")
    if not body.startswith("collect") or not m:
        return Objective("other", text[:(done or progress).start()].strip(), finished, *count)
    place = m[1]
    if place:
        field = field_called(place)
        return Objective("collect" if field else "other", field or place, finished, *count)
    color = next((c for c in ("red", "blue", "white") if body.endswith(c + "pollen")), "any")
    return Objective("collect", color, finished, *count)


STORY = {giver: [re.sub(r"\W", "", t.lower()) for t in titles] for giver, titles in json.loads(
    (Path(__file__).parent / "data" / "story_quests.json").read_text("utf-8")).items()
    if giver != "source"}


def giver_of(title):
    """Repeatable quests start with the giver's name. Story quests don't, so those are looked up:
    missing one would make us walk to a bear whose quest is already half done."""
    plain = re.sub(r"\W", "", title.lower())
    for giver, titles in STORY.items():
        if difflib.get_close_matches(plain, titles, 1, 0.88):
            return giver
    m = re.match(r"\s*(\w+)\s*(?:bear|bee)\s*:", title, re.I)
    return re.sub(r"(bear|bee)$", "", m[1].lower()) if m else "other"


def event_giver(title):
    """Event quests are called "Polar Bear's Beesmas Feast". A giver can have one of these beside
    the normal quest."""
    m = re.match(r"\W*(\w+?)\s*(?:bear|bee)\W?s\W*\w", title, re.I)
    return m[1].lower() if m and m[1].lower() in GIVERS else None


def unread(text):
    """A goal whose progress couldn't be read is still a goal. Taken for a title, it would cut the
    quest in two, and the first half could look finished."""
    if re.match(r"\W*(collect|defeat|kill|use|craft|feed|donate|obtain|earn|complete|purchase|equip)\s*[\d]", text, re.I):
        return Objective("other", text)
    return None


def amount(text):
    """The digits of the first number: "Collect 4OOoO Pollen" -> "40000"."""
    m = re.search(r"\d[\doO.,]*", text)
    return re.sub(r"\D", "", m[0].lower().replace("o", "0")) if m else ""


def alike(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 1.0


class Log:
    """Collects pages while scrolling and turns them into quests."""

    def __init__(self):
        self.quests = {}   # title -> {objective key: Objective}
        self.title = None
        self.last_page = {}  # objective -> [(quest, amount)] it belonged to on the previous page
        self.ended = False

    def add(self, lines, height):
        """Returns True if this page showed anything new."""
        new, owners, titled = False, {}, False
        for b in blocks(lines):
            if b.top < 6 or b.bottom > height - 12:
                continue  # may be cut off; the next page shows it whole
            o = objective(b.text) or unread(b.text)
            key = re.sub(r"\W|\d", "", ((o.what or o.target) if o else b.text).lower())
            if len(key) < 3:
                continue
            if o is None:
                if key in ("questmenu", "alwayspin"):
                    continue
                titled = True
                self.title = next((t for t in self.quests if _same(t, b.text)), b.text)
                new |= self.title not in self.quests
                self.quests.setdefault(self.title, {})
            else:
                # Above the first title, an overlapping line keeps the quest it had before.
                # Two quests can both want pollen from Clover, so the amount has to fit as well.
                size = amount(b.text)
                if not titled:
                    fits = [(alike(size, s), t) for t, s in self.last_page.get((o.action, key), ())]
                    if fits and max(fits)[0] > 0.7:
                        self.title = max(fits)[1]
                if self.title is None:
                    continue
                owners.setdefault((o.action, key), []).append((self.title, size))
                gift = re.search(r"to\s?give\s?to\s?(\w+?)\s?bear", b.text, re.I)
                if gift and gift[1].lower() in GIVERS and gift[1].lower() not in (
                        giver_of(self.title), event_giver(self.title)):
                    continue  # its own title wasn't read, and this quest could never be complete
                known = self.quests[self.title]
                new |= (o.action, key) not in known
                known[o.action, key] = o
        self.last_page = owners
        return new

    def found_all(self, givers):
        """Every giver's quest was read to its end (another title followed it), so stop early."""
        past = {giver_of(t) for t, objs in self.quests.items() if objs and t != self.title}
        return bool(givers) and set(givers) <= past

    def events(self):
        """The event quests, if the whole log was read; [] otherwise, for we may have half of one."""
        if not self.ended:
            return []
        return [Quest(giver, State.COMPLETE if all(o.done for o in objs.values()) else State.ACTIVE, title,
                      tuple(objs.values()))
                for title, objs in self.quests.items() if objs and (giver := event_giver(title))]

    def result(self, givers):
        out = []
        for title, objectives in self.quests.items():
            giver, objs = giver_of(title), tuple(objectives.values())
            if giver not in givers:
                continue
            state = (State.UNREADABLE if not objs else
                     State.COMPLETE if all(o.done for o in objs) else State.ACTIVE)
            out.append(Quest(giver, state, title.split(":")[-1].strip(), objs))
        seen = {q.giver for q in out}
        blank = State.MISSING if self.ended and self.quests else State.UNREADABLE
        return out + [Quest(g, blank) for g in givers if g not in seen]


def _same(a, b):
    a, b = (re.sub(r"\W", "", t.lower()) for t in (a, b))
    return a == b
