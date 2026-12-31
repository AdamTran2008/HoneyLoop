"""Where is the field? Adding up our steps goes wrong after a while, so we look at the ground.

In the middle of a field we learn which colours its ground has. Later the picture is cut into
small blocks, and a block with about the same mix of colours is field. That works for every field
without training, also at night, because it learns again on each visit and keeps adjusting.
Picked flowers leave white squares, so only grass counts, and all that lies between grass is field.
"""
import cv2
import numpy as np

from . import vision

ROWS, COLS = 18, 32           # blocks in the picture
HUES, SATS = 12, 4            # colour bins; the brightness is left out, it changes at night
PLAYER = (0.50, 0.55)
SAME = 0.6                    # how much of the colour mix must match; Pumpkin is 0.5 like Pine Tree
# Fractions of the picture's height for one stud, sideways and away from the camera.
STUD = (0.0129, 0.009)


def mixes(image):
    """The mix of colours of each block, as an array (ROWS, COLS, bins). White, grey and black
    are left out."""
    small = cv2.resize(image, (COLS * 12, ROWS * 12), interpolation=cv2.INTER_AREA)
    h, s, _ = cv2.split(cv2.cvtColor(small, cv2.COLOR_BGR2HSV))
    sat = np.digitize(s, (45, 100, 170))
    # Without colour the hue means nothing.
    bins = np.where(sat == 0, 0, 1 + (sat - 1) * HUES + h // 15).astype(int)
    n = 1 + (SATS - 1) * HUES
    blocks = bins.reshape(ROWS, 12, COLS, 12).transpose(0, 2, 1, 3).reshape(ROWS * COLS, -1)
    out = np.zeros((ROWS * COLS, n), np.float32)
    np.add.at(out, (np.repeat(np.arange(ROWS * COLS), 144), blocks.ravel()), 1 / 144)
    return out.reshape(ROWS, COLS, n)[:, :, 1:]


def path_in_front(image, field):
    """The row of blocks where a path runs across the whole width of the field in front of us, or
    None. Such a path is narrower than a block, so in the blocks it hardly shows."""
    small = cv2.resize(image, (COLS * 12, ROWS * 12), interpolation=cv2.INTER_AREA)
    colourful = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)[..., 1] >= 45
    wide = np.repeat(np.repeat(field, 12, axis=0), 12, axis=1)
    first, run = int(PLAYER[1] * ROWS * 12) - 14, 0  # we can be standing on its edge
    share = [colourful[y][wide[y]].mean() if wide[y].sum() > 60 else 1.0 for y in range(first, ROWS * 12)]
    for n, s in enumerate(share):
        run = run + 1 if s < 0.25 else 0
        # Grass before and behind it. A bright flash or a cloud has no such sharp edges.
        if run >= 4 and max(share[max(0, n - 16):n], default=0) > 0.6 and max(share[n:n + 16]) > 0.6:
            return (first + n - run + 1) // 12
    return None


def path_is_behind(image):
    """Have we just crossed a path while walking forwards? Then it lies right in front of the
    camera, between the field we came from and ours."""
    middle = np.zeros((ROWS, COLS), bool)
    middle[:, COLS // 4:3 * COLS // 4] = True
    return path_in_front(image, middle) is not None


def merged(m):
    """The same mixes without telling strong from very strong colour, which differs at night."""
    parts = m.reshape(*m.shape[:-1], SATS - 1, HUES)
    return np.concatenate([parts[..., 0, :], parts[..., 1:, :].sum(axis=-2)], axis=-1)


class Ground:
    """Create it in the middle of the field, then call `look` now and then."""

    def __init__(self, image):
        self.size, self.field, self.home, self.here = image.shape[:2], None, None, True
        self.middle, self.outside, self.mix, self.full = None, 0, None, None
        self.fills = False
        self.dark, self.relearn = vision.night(image), 0  # looks to go with the other light
        self.wide = None  # how many blocks wide the field was in each row when we came
        m = mixes(image)
        r, c = self.spot(*PLAYER)
        part = m[r - 2:r + 5, c - 8:c + 9].reshape(-1, m.shape[2])
        grass = part[part.sum(axis=1) > 0.45]
        if len(grass) >= 6:
            self.mix = np.median(grass, axis=0)
            self.first = self.mix
            self.look(image, (0.0, 0.0))

    @staticmethod
    def spot(x, y):
        return min(ROWS - 1, max(0, int(y * ROWS))), min(COLS - 1, max(0, int(x * COLS)))

    @staticmethod
    def hull(parts):
        out = np.zeros((ROWS, COLS), np.uint8)
        cv2.fillConvexPoly(out, cv2.convexHull(np.vstack(parts).astype(np.int32)), 1)
        return out

    def look(self, image, pos):
        """`pos` is where we think we are, in studs from the middle. Returns a better guess, or
        the same one if too little of the field can be seen."""
        if self.mix is None:
            return pos
        m = mixes(image)
        soft = np.stack([cv2.blur(m[:, :, b], (3, 3)) for b in range(m.shape[2])], axis=2)
        dark = vision.night(image)
        if self.dark is None:
            self.dark = dark
        elif dark is not None and dark != self.dark:  # night fell, or it got light again
            self.dark, self.relearn = dark, 25
        least = (0.03 if self.home is None or self.outside < 2 else 0.014) * ROWS * COLS
        for mix in (self.mix, self.first):  # glowing things can have spoilt what we learned
            a, b = (merged(soft), merged(mix)) if self.relearn else (soft, mix)
            same = (np.minimum(a, b).sum(axis=2) > SAME * b.sum()).astype(np.uint8)
            same[:3] = 0  # honey, pollen and menus
            n, label, info, _ = cv2.connectedComponentsWithStats(same, connectivity=4)
            if info[1:, cv2.CC_STAT_AREA].max(initial=0) >= least:
                self.mix = mix
                break
        h, w = self.size
        area = info[:, cv2.CC_STAT_AREA]
        block, stud = np.array((w / COLS, h / ROWS)), np.array(STUD) * h
        # Another field can look alike, so start with the part nearest to us. Others join it only
        # while the whole stays about as large as the field looked when we came.
        me = np.array(PLAYER) * (COLS, ROWS)
        parts = [np.argwhere(label == i)[:, ::-1] for i in range(1, n) if area[i] >= 5]
        if pos[1] < -4:  # past the middle, so what is only above us isn't it, such as the green shop
            parts = [p for p in parts if p[:, 1].max() >= me[1] - 1]
        # From further away it looks smaller.
        if not parts or max(map(len, parts)) < least:
            self.field, self.here = None, False
            self.outside += 1
            return pos
        parts.sort(key=lambda p: np.hypot(*(p + 0.5 - me).T).min() - 0.02 * len(p))
        whole = self.hull(parts[:1])
        used = parts[:1]
        middle = parts[0].mean(axis=0)
        # Right beside a wall the camera comes closer and everything looks wider.
        large = self.home is not None and whole.sum() > 0.12 * self.full
        for p in sorted(parts[1:], key=lambda p: np.hypot(*(p.mean(axis=0) - middle))):
            more = self.hull(used + [p])
            if self.home is None:
                # No flowers are picked yet, so our field is nearly one piece: a part that brings
                # much other ground along, such as a path, belongs to a neighbour.
                extra = int(more.sum()) - int(whole.sum())
                fits = len(p) >= 0.3 * extra or extra <= 0.15 * whole.sum()
            else:
                fits = more.sum() <= 1.15 * self.full and not (large and self.too_wide(more))
            if fits:
                used, whole = used + [p], more
        cut = path_in_front(image, whole > 0)
        if cut is not None and whole[:max(cut, int(me[1]))].sum() >= 5:  # else all of it is in front of it
            whole[max(cut, int(me[1])):] = 0
        self.field = whole > 0
        rows, cols = np.nonzero(self.field)
        self.middle = np.array((cols.mean() + 0.5, rows.mean() + 0.5)) * block
        r, c = self.spot(*PLAYER)
        self.here = bool(self.field[r - 1:r + 2, c - 1:c + 2].mean() > 0.3)
        self.outside = 0 if self.here else self.outside + 1
        near = same[r - 1:r + 4, c - 3:c + 4] > 0
        if near.mean() > 0.6:  # the light changes slowly, so keep learning
            speed = 0.12 if self.relearn else 0.025
            self.mix = (1 - speed) * self.mix + speed * m[r - 1:r + 4, c - 3:c + 4][near].mean(axis=0)
            self.relearn = max(0, self.relearn - 1)
        if self.home is None:
            self.home, self.full = self.middle, self.field.sum()
            self.wide = self.field.sum(axis=1)
            self.sides, self.far = self.edges(), 0
            self.fills = self.field[-1].any()  # from the middle it goes on below the picture
        x, y = (float(v) for v in (self.home - self.middle) / stud)
        size = self.field.sum() / self.full
        side = self.sideways(stud[0] / block[0])
        if side is None and 0.8 < size < 1.25 and self.whole():
            side = x
        if side is None:
            side = pos[0]
        elif abs(side - pos[0]) > 20 and self.far < 25:
            # We can't have jumped that far. A neighbour that looks alike would say this.
            self.far += 1
            side = pos[0]
        else:
            self.far = 0
        if 0.8 < size < 1.25:
            return side, y
        # From the near edge it looks smaller and ends above the bottom of the picture. How far
        # we are to the side is unsure then, because a tree or a rock often hides a part.
        if size <= 0.8 and self.fills and y > 0 and not self.field[-1].any():
            return side, y
        return side, pos[1]

    def whole(self):
        """Is it as wide as it was in most rows? Then nothing large hides a part of it."""
        seen = self.wide > 0
        return bool(np.mean(np.abs(self.field.sum(axis=1)[seen] / self.wide[seen] - 1) < 0.25) > 0.7)

    def edges(self):
        """{row: (left, right)} of the field, for the rows in which both lie inside the picture."""
        out = {}
        for r in np.nonzero(self.field.any(axis=1))[0]:
            c = np.nonzero(self.field[r])[0]
            if c[0] > 0 and c[-1] < COLS - 1 and len(c) >= 3:
                out[int(r)] = float(c[0]), float(c[-1] + 1)
        return out

    def sideways(self, stud):
        """How many studs we are to the side of where we came, from both edges of the field. In
        the same row it always looks equally wide, so rows in which it doesn't are partly hidden.
        `stud` is the width of one stud in blocks where we stand. None if too few rows are clear."""
        me = PLAYER[1] * ROWS
        across = [(b - a) for r, (a, b) in self.sides.items() if abs(r - me) <= 1.5]
        if not across:
            return None
        width, found = np.mean(across) / stud, []  # of the whole field, in studs
        for r, (a, b) in self.edges().items():
            if r in self.sides:
                a0, b0 = self.sides[r]
                if 0.8 < (b - a) / (b0 - a0) < 1.25:
                    found.append(((a0 + b0) - (a + b)) / 2 / (b0 - a0) * width)
        return float(np.median(found)) if len(found) >= 3 else None

    def too_wide(self, area):
        """The camera moves along with us, so in the same row of the picture a field always looks
        about equally wide. Wider means that a neighbour was added to it."""
        if self.wide is None:
            return False
        known = (self.wide > 0) & (self.wide < COLS - 2)
        return bool((area.sum(axis=1)[known] > 1.6 * self.wide[known] + 1).any())

    def on_field(self, x, y):
        """Is the ground below this token part of the field? True as well if we never knew."""
        if self.mix is None or self.home is None:
            return True
        r, c = self.spot(x / self.size[1], y / self.size[0] + 0.03)
        return self.field is not None and bool(self.field[max(0, r - 1):r + 2, max(0, c - 1):c + 2].mean() > 0.4)

    def fence(self, keys):
        """Leave out the keys that lead over the edge, which is about 9 studs ahead.
        Never "w": the far end is hard to see, and from the near edge it is the only way back."""
        if self.field is None or not self.here:
            return keys
        r, c = self.spot(*PLAYER)
        steps = {"s": (2, 0), "a": (0, -2), "d": (0, 2)}  # our feet are a bit lower
        return tuple(k for k in keys if k == "w" or self.field[min(ROWS - 1, max(0, r + steps[k][0])),
                                                   min(COLS - 1, max(0, c + steps[k][1]))])

    def inwards(self):
        """The keys that lead to the middle of the field as we see it."""
        dx, dy = self.middle[0] - PLAYER[0] * self.size[1], self.middle[1] - PLAYER[1] * self.size[0]
        return tuple(k for k, far in (("d", dx), ("a", -dx), ("s", dy), ("w", -dy)) if far > 0.03 * self.size[0])

    @property
    def blind(self):
        """We knew the field, but can't see it now: fog, or something large in front of us."""
        return self.mix is not None and self.field is None and self.outside >= 2

    def way_back(self):
        """(dx, dy) on the screen to the middle of the field while we are beside it, else None."""
        if self.field is None or self.outside < 2:
            return None
        h, w = self.size
        return self.middle[0] - PLAYER[0] * w, self.middle[1] - PLAYER[1] * h
