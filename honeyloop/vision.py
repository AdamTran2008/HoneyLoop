"""Read game UI from pixels: templates, backpack, free hives.

Images are BGR numpy arrays. Every reader returns None when unsure instead of guessing.
Template images and pixel offsets come from Natro Macro (GPL-3.0).
"""
from functools import lru_cache

import cv2
import numpy as np

from .config import ROOT

IMG = ROOT / "honeyloop" / "data" / "img"


@lru_cache(maxsize=None)
def template(name):
    raw = cv2.imread(str(IMG / f"{name}.png"), cv2.IMREAD_UNCHANGED)
    if raw is None:
        raise FileNotFoundError(name)
    if raw.dtype != np.uint8:
        raw = (raw // 257).astype(np.uint8)
    if raw.ndim == 2:
        raw = cv2.cvtColor(raw, cv2.COLOR_GRAY2BGRA)
    if raw.shape[2] == 3:
        raw = cv2.cvtColor(raw, cv2.COLOR_BGR2BGRA)
    return raw[:, :, :3], raw[:, :, 3] > 0


def find(image, name, tolerance, misses=0.0):
    """(x, y) where the visible template pixels are within `tolerance`, else None.

    misses: fraction of pixels allowed to differ, for text the game renders slightly
    differently. With misses the best match wins, otherwise the topmost one.
    """
    tmpl, mask = template(name)
    h, w = tmpl.shape[:2]
    if image.shape[0] < h or image.shape[1] < w or not mask.any():
        return None
    m3 = np.repeat(mask[:, :, None], 3, 2).astype(np.float32)
    # Cheap filter first: squared error can't exceed this at a true match.
    sq = cv2.matchTemplate(image.astype(np.float32), tmpl.astype(np.float32), cv2.TM_SQDIFF, mask=m3)
    limit = (tolerance ** 2 + 1 + misses * 255 ** 2) * mask.sum() * 3
    spots = np.argwhere(sq <= limit)
    if misses:
        spots = sorted(spots, key=lambda p: sq[p[0], p[1]])
    for y, x in spots[:2000]:
        diff = np.abs(image[y:y + h, x:x + w].astype(int) - tmpl.astype(int)).max(axis=2)[mask]
        if (diff > tolerance).mean() <= misses:
            return int(x), int(y)
    return None


def ui_offset(image):
    """How far down the game UI sits, from the "Pollen" label. None if it isn't visible."""
    mid = image.shape[1] // 2
    area = image[:100, max(0, mid - 5):mid + 65].copy()
    # In a dark place the black background would match the dark letters, so blank those rows.
    area[(area.min(axis=2) > 140).mean(axis=1) < 0.3] = 255
    p = find(area, "bm_toppollen", 60, misses=0.2)
    if p is None:
        return None
    _, mask = template("bm_toppollen")
    panel = area[p[1]:p[1] + mask.shape[0], p[0]:p[0] + mask.shape[1]][~mask]
    # Dark text must sit on the pale panel, or a black loading screen would match.
    return p[1] - 14 if np.median(panel) > 150 else None


def disconnected(image):
    """Roblox's own "Disconnected" box, in the middle of the window."""
    h, w = image.shape[:2]
    return find(image[max(0, h // 2 - 170):h // 2 + 80, max(0, w // 2 - 210):w // 2 + 210],
                "bm_disconnected", 40, misses=0.12) is not None


# --- the hive, seen with "View Hive" --------------------------------------------------
def hive_cell(i, shape):
    """Middle of cell i (0 = bottom left, row by row). The view scales with the height."""
    row, col = divmod(i, 5)
    s = shape[0] / 1009
    x = (762, 862, 960, 1060, 1160)[col] - 960
    y = (893 if col % 2 else 940) - 94.4 * row
    return round(shape[1] / 2 + x * s), round(y * s)


def gifted(image, i):
    """Does this cell have the bright walls of a gifted bee? None when it's too dark to be sure.
    A bee with a yellow face also says True: better one bee too many protected than one too few."""
    x, y = hive_cell(i, image.shape)
    s = image.shape[0] / 1009
    dx, dy = round(65 * s), round(50 * s)
    part = image[max(0, y - dy):y + dy, x - dx:x + dx]
    if part.shape[:2] != (2 * dy, 2 * dx):
        return None
    mask = np.zeros(part.shape[:2], np.uint8)
    six = [(-52, 0), (-27, -40), (27, -40), (52, 0), (27, 40), (-27, 40)]
    cv2.fillPoly(mask, [np.array([[dx + a * s, dy + b * s] for a, b in six]).round().astype(int)], 1)
    b, g, r = part.reshape(-1, 3).T
    inside = mask.ravel() > 0
    if np.percentile(r[~inside], 80) < 215:  # the golden frame, as bright as by day?
        return None
    return bool(((r > 235) & (g > 225) & (b < 60))[inside].mean() > 0.02)


def royal_jelly(image):
    """Where the Royal Jelly is on the "Use Item" page of a bee: the middle of its icon."""
    h, w = image.shape[:2]
    x1, y1 = w // 2 - 155, int(h * .4) + 60
    p = find(image[y1:y1 + 170, x1:x1 + 310], "royal_jelly", 45, misses=0.08)
    return p and (x1 + p[0] + 16, y1 + p[1] + 14)


def empty_prompt(area):
    """The "To Make Honey, Collect Pollen" banner: we are at our hive with an empty bag.

    Its letters are drawn slightly differently from the template, so match loosely, but only
    thin white strokes on the blue banner. Solid white (sky, the E key) would match anything.
    """
    area, i = area.copy(), area.astype(int)
    white = (area.min(axis=2) > 200).astype(np.uint8)
    solid = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
    area[cv2.dilate(solid, np.ones((5, 5), np.uint8)) > 0] = 0
    area[((i[:, :, 0] - i[:, :, 2]) > 80).mean(axis=1) < 0.2] = 0
    return find(area, "bm_collectpollen", 20, misses=0.1) is not None


MENU_X = {"eggs": 28, "quest": 84, "bees": 140, "badges": 196, "system": 252, "shop": 308}


def open_menu(image, offset_y):
    """Which left-hand menu is open. Its button turns from see-through to solid white."""
    y = offset_y + 108
    for name, x in MENU_X.items():
        if (image[y - 20:y + 20, x - 20:x + 20].min(axis=2) >= 250).mean() > 0.2:
            return name
    return None


def haste(image, offset_y):
    """How many haste stacks are running (0 = none). Each makes you walk 10% faster.

    The icon is a grey runner on a white pane that drains downwards, in the row of buffs.
    Melody has the same white pane, but with a black note where the runner has none.
    """
    strip = image[offset_y + 36:offset_y + 74]
    for x in range(0, 38 * 14, 38):
        cell = strip[:, x + 1:x + 39]
        if cell.shape != (38, 38, 3):
            break
        low, high = cell.min(axis=2), cell.max(axis=2)
        pane = ((low > 225) & (high < 250))[-4:, :24].mean()
        if pane < 0.5 or (high[-12:-2, :14] < 60).mean() > 0.25:
            continue
        digit = cell[19:, 19:]
        if (digit.max(axis=2) < 60).mean() < 0.08:  # no outlined number: a single stack
            return 1
        grey = cv2.cvtColor(strip[19:, x + 20:x + 42], cv2.COLOR_BGR2GRAY)
        sheet = cv2.imread(str(IMG / "haste_digits.png"), 0)
        scores = [cv2.matchTemplate(grey, sheet[:, i:i + 12], cv2.TM_CCOEFF_NORMED).max()
                  for i in range(0, sheet.shape[1], 12)]
        best = int(np.argmax(scores))
        return best + 2 if scores[best] > 0.5 else 1  # the icon is still popping in
    return 0


BEARS = [f"boost_bear_{b}" for b in ("brown", "black", "panda", "polar", "gummy", "science", "mother")]


def boosts(image, offset_y):
    """(studs a second to add, number to multiply by) for speed boosts other than haste.

    Each boost has an icon in the row of buffs, recognised by one line of its pixels. Icons,
    lines and numbers come from Natro Macro. In 243 recorded pictures every bear differed by 42
    at most and everything else by 55 or more. We have no pictures of oil or smoothie, so those
    keep Natro's strict limit."""
    line = image[offset_y + 73:offset_y + 75, :38 * 18]
    if line.shape[0] != 2:
        return 0, 1.0

    def seen(name, close):
        icon = cv2.imread(str(IMG / f"{name}.png")) if name not in _ICONS else _ICONS[name]
        _ICONS[name] = icon
        for row in line:  # the largest difference in any pixel, at every place along the row
            wide = np.lib.stride_tricks.sliding_window_view(row.astype(int), icon.shape[1], axis=0)
            off = np.abs(wide - icon[0].astype(int).T[None]).max(axis=(1, 2))
            if off.min() <= close:
                return True
        return False
    add = 4 if any(seen(b, 48) for b in BEARS) else 0
    times = (1.2 if seen("boost_oil", 4) else 1) * (1.25 if seen("boost_smoothie", 4) else 1)
    plus = (np.abs(line.astype(int) - (0x4c, 0xdb, 0xed)).max(axis=2) <= 2).all(axis=0)
    if (np.convolve(plus, np.ones(20), "valid") >= 20).any():  # Haste+ is one solid colour
        times *= 2
    return add, times


_ICONS = {}
BAR_X, BAR_W = 59, 220  # the pollen bar, relative to the middle of the window


def backpack(image, offset_y):
    """Percent full, measured as the coloured part of the pollen bar.

    offset_y must come from ui_offset, so an empty bar isn't confused with a hidden one.
    """
    if offset_y is None:
        return None
    x, y = image.shape[1] // 2 + BAR_X, offset_y + 6
    if y < 0 or y >= image.shape[0] or x + BAR_W > image.shape[1]:
        return None
    line = image[y, x:x + BAR_W].astype(int)
    coloured = line.max(axis=1) - line.min(axis=1) > 90  # fill is vivid, the rest is grey
    grey = np.flatnonzero(~coloured)
    return 100.0 * (grey[0] if len(grey) else BAR_W) / BAR_W


def facing_hives(image):
    """Score 0-1 for how squarely the camera faces the golden wall behind the hives.

    Seen from the side the wall fills only one half, so the emptier half is the score.
    """
    gold = _gold(image)
    w = image.shape[1]
    return float(min(gold[:, :w // 2].mean(), gold[:, w // 2:].mean()))


def facing_own_hive(image):
    """The same when we stand on our own pad: our honeycomb in the middle counts as well, because
    the last hive has no wall on its left. The right way scores 0.2 or more, others up to 0.18."""
    gold = _gold(image)
    w = image.shape[1]
    return facing_hives(image) + float(min(gold[:, int(w * .36):w // 2].mean(), gold[:, w // 2:int(w * .64)].mean()))


def last_hive(image):
    """Are we on the pad of hive 6, camera at the hives? Nothing golden is left of it, and the
    honeycomb of hive 5 is on the right."""
    gold = _gold(image)
    w = image.shape[1]
    return bool(facing_own_hive(image) > 0.16 and gold[:, int(w * .22):int(w * .38)].mean() < 0.08
                and gold[:, int(w * .6):int(w * .8)].mean() > 0.3)


def _gold(image):
    h = image.shape[0]
    b, g, r = (image[int(h * .12):int(h * .45), :, k].astype(int) for k in range(3))
    return (r > 110) & (r - b > 70) & (g > r * .55) & (g < r * .93)


def pollen_digits(image, offset_y):
    """The white text on the pollen bar as a mask. If it stops changing we aren't gathering."""
    x = image.shape[1] // 2 + BAR_X
    return image[offset_y + 8:offset_y + 30, x:x + BAR_W].min(axis=2) > 215


def free_hives(image):
    """Hive slots (1 = nearest the cannon ramp) marked by a red arrow, seen from spawn.

    Measured on the live game: pads sit in a row just above a third of the way down.
    """
    h, w = image.shape[:2]
    middles = {1: 0.886, 2: 0.690, 3: 0.497, 4: 0.302, 5: 0.112}  # fraction of 1920x1009
    b, g, r = (image[int(h * 0.298):int(h * 0.325)].astype(int)[:, :, i] for i in range(3))
    red = (r > 240) & (g < 110) & (b < 110)  # arrows glow; red bees and painted pads don't
    out = []
    for slot, m in middles.items():
        x = int(w / 2 + (m - 0.5) * 1920 * h / 1009)
        span = int(0.035 * h)
        if red[:, max(0, x - span):max(0, x + span)].sum() > 0.00015 * h * h:
            out.append(slot)
    return out


def pick_hive(free, skip=()):
    """Which hive to walk to: the free one nearest to spawn, which faces hive 3. Hive 6 is out of
    view from there, so it is worth a try only when no other is free. None if all were tried."""
    left = [s for s in free if s not in skip]
    if left:
        return min(left, key=lambda s: abs(s - 3))
    return None if 6 in skip else 6


def _solid(image, colors, close):
    """Pixels within `close` of any of these BGR colours."""
    out = np.zeros(image.shape[:2], np.uint8)
    for c in colors:
        low, high = np.clip(np.array([c, c]) + [[-close], [close]], 0, 255)
        out |= cv2.inRange(image, low.astype(np.uint8), high.astype(np.uint8))
    return out


def health_bars(image):
    """[(x, y, share of health left)] for each monster's bar: bright green, dark red where lost."""
    h, w = image.shape[:2]
    green = _solid(image, [(68, 231, 31)], 5)
    red = _solid(image, [(26, 19, 107)], 5)
    n, _, stats, _ = cv2.connectedComponentsWithStats(green | red, connectivity=4)
    bars = []
    for x, y, bw, bh, area in stats[1:n]:
        if bw < 20 or bh < 4 or bw < 3 * bh or area < 0.5 * bw * bh or y < h * 0.1:
            continue
        if area < 0.85 * bw * bh:  # "HP: 115" is written in it: then the edges have to be solid
            part = (green | red)[y:y + bh, x:x + bw] > 0
            if bh < 10 or min(part[1].mean(), part[-2].mean(), part[:, 1].mean(), part[:, -2].mean()) < 0.85:
                continue
        bars.append((int(x + bw / 2), int(y + bh / 2),
                     float((green[y:y + bh, x:x + bw] > 0).sum() / area)))
    return bars


def boss_bar(image):
    """(x, y, share of health left) of a boss, or None. A boss shows its health as text on the
    bar, under a brown bar with the time left. Only the two together count as a boss."""
    time = _solid(image, [(73, 114, 157)], 6)
    life = _solid(image, [(68, 231, 31)], 6), _solid(image, [(26, 19, 107)], 6)
    n, _, stats, _ = cv2.connectedComponentsWithStats(time, connectivity=8)
    for x, y, bw, bh, area in stats[1:n]:
        if bw < 6 or bh < 5 or area < 0.35 * bw * bh:
            continue
        top, end = y + bh, y + 3 * bh  # the health bar is as tall, just below, same left edge
        below = (life[0] | life[1])[top:end, x:x + max(bw, bh * 3)] > 0
        rows = below.mean(axis=1) > 0.6
        if not 2 <= rows.sum() <= bh + 2 or not below[rows][:, :3].all():
            continue
        row = top + int(np.argmax(rows))
        right = x
        both = (life[0] | life[1])[row] > 0
        while right < len(both) and both[right]:
            right += 1
        return (int((x + right) / 2), int(top + bh), float((life[0][row, x:right] > 0).mean()))
    return None


def night(image):
    """True / False from how bright the grass is (about 65 at night, 125 or more by day, on
    our own recordings), or None when there is too little grass to tell."""
    h = image.shape[0]
    low = image[h // 2:int(h * 0.85)].astype(np.int16)
    b, g, r = low[..., 0], low[..., 1], low[..., 2]
    grass = g[(g > 1.5 * r) & (g > 1.4 * b) & (g > 30)]
    return bool(np.median(grass) < 85) if grass.size > 0.05 * g.size else None


def night_at_spawn(image):
    """The same, looking at the hives, where snow or wood can hide the grass. On our recordings
    the ground is 108-127 at night and 147-241 by day. None when we aren't looking at them."""
    if facing_hives(image) < 0.12:
        return None
    h = image.shape[0]
    return bool(np.median(image[h // 2:int(h * .8)].max(axis=2)) < 137)


def hotbar_slot(image, slot):
    """Where hotbar slot 1-7 is: (x, y, size). The bar is centred at the bottom."""
    h, w = image.shape[:2]
    return int(w / 2 - 229 + (slot - 1) * 75), h - 70, 66


def board(image, tiles):
    """Centres of the memory match cards, from Natro Macro (GPL-3.0)."""
    h, w = image.shape[:2]
    cols, left = (5, w // 2 - 160) if tiles == 20 else (4, w // 2 - 120)
    return [(left + 80 * c, h // 2 - 120 + 80 * r) for c in range(cols) for r in range(4)]


def slot_from_tiles(tiles, first=-4.5, each=9.2):
    """Hive slot from how far we walked right until the side of the ramp stopped us."""
    slot = round((tiles - first) / each)
    return slot if 1 <= slot <= 6 and abs(tiles - first - slot * each) < 0.35 * each else None


def small(image):
    """The middle of the picture, small and grey, to see whether we are moving."""
    h = image.shape[0]
    return cv2.cvtColor(cv2.resize(image[int(h * .12):int(h * .85)], (480, 180)), cv2.COLOR_BGR2GRAY)


def stands_still(before, now):
    """Walking changed these small pictures by 9 to 31 a pixel, a wall in front of us by 4 at
    most, with bees flying about."""
    return float(np.abs(now.astype(np.float32) - before).mean()) < 6


