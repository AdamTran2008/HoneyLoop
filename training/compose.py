"""Teach the detector tokens this account cannot get: draw them as 3D coins on our own field frames.

Every token is a coin: a picture on both faces and a plain rim. So one flat picture is enough to
draw it from any angle. The drawn frames are for training only. The score still comes from real,
held-out recordings (train.py) and real photos of rare tokens (rare.py)."""
import argparse
import shutil

import cv2
import numpy as np

from honeyloop.config import ROOT
from honeyloop.detector import in_field
from training.art import path
from training.token_list import KINDS
from training.train import split

OUT = ROOT / "data" / "drawn"
TEAL, ORANGE, PINK = (200, 205, 95), (75, 130, 215), (120, 30, 225)  # BGR, from in-game photos
N = 256  # texture size


def texture(kind, name, rng=None):
    """The coin's face as N x N BGR, and the colour of its rim."""
    art = cv2.imread(str(path(kind, name)), cv2.IMREAD_UNCHANGED)
    if name == "Bear Morph":  # a sheet of bear faces, 3 wide and 4 high; a token shows one
        h, w = art.shape[0] // 4, art.shape[1] // 3
        r, c = (int(rng.integers(4)), int(rng.integers(3))) if rng else (0, 0)
        art = art[r * h:(r + 1) * h, c * w:(c + 1) * w]
    ys, xs = np.nonzero(art[..., 3] > 20)
    art = art[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    if kind == "ability":
        art = cv2.resize(art, (N, N), interpolation=cv2.INTER_AREA)
        yy, xx = np.mgrid[:N, :N] - (N - 1) / 2
        d = np.hypot(yy, xx) / (N / 2)
        ring = art[(d > .86) & (d < .95) & (art[..., 3] > 200)][:, :3]
        rim = np.median(ring, axis=0) if len(ring) else np.array([200, 200, 200])
        face = np.full((N, N, 3), rim, np.float32)
        x = y = 0
    else:
        rim = np.array({"item": TEAL, "beequip": ORANGE, "sticker": PINK}[kind], np.float32)
        face = np.full((N, N, 3), rim, np.float32)
        if kind == "sticker":  # white flower behind the sticker
            for a in np.linspace(0, 2 * np.pi, 9)[:-1]:
                cv2.circle(face, (int(N / 2 + 78 * np.cos(a)), int(N / 2 + 78 * np.sin(a))), 30,
                           (235, 235, 240), -1)
        k = N * (rng.uniform(.8, .98) if rng else .9) / max(art.shape[:2])
        art = cv2.resize(art, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
        y, x = (N - art.shape[0]) // 2, (N - art.shape[1]) // 2
    h, w = art.shape[:2]
    m = art[..., 3:].astype(np.float32) / 255
    face[y:y + h, x:x + w] = art[..., :3] * m + face[y:y + h, x:x + w] * (1 - m)
    return face, rim


def coin(face, rim, radius, yaw, pitch, roll, thick=.13):
    """Draw the coin. Returns (BGR, alpha 0..1), cropped to the coin."""
    cy, sy, cp, sp, cr, sr = (f(a) for a in (yaw, pitch, roll) for f in (np.cos, np.sin))
    R = (np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
         @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
         @ np.array([[cr, -sr, 0], [sr, cr, 0], [0, 0, 1]]))
    side = thick if R[2, 2] >= 0 else -thick  # the face that looks at the camera
    size = int(radius * 2.4) + 4

    def project(pts):
        q = np.asarray(pts, np.float64) @ R.T
        return (q[:, :2] / (1 - q[:, 2:] * .08) * radius + size / 2).astype(np.float32)

    a = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    ring = np.stack([np.cos(a), np.sin(a)], 1)
    near = project(np.c_[ring, np.full(48, side)])
    far = project(np.c_[ring, np.full(48, -side)])
    img, alpha = np.zeros((size, size, 3), np.float32), np.zeros((size, size), np.float32)
    hull = cv2.convexHull(np.vstack([near, far]))
    cv2.fillConvexPoly(alpha, np.round(hull * 16).astype(np.int32), 1, cv2.LINE_AA, 4)
    img[:] = rim * .8
    # Mirror the picture on the back so it always reads the right way round, like in the game.
    x = 1 if side > 0 else -1
    H = cv2.getPerspectiveTransform(
        np.float32([[0, 0], [N, 0], [N, N], [0, N]]),
        project([[-x, -1, side], [x, -1, side], [x, 1, side], [-x, 1, side]]))
    warped = cv2.warpPerspective(face, H, (size, size), flags=cv2.INTER_AREA,
                                 borderMode=cv2.BORDER_REPLICATE)
    m = np.zeros((size, size), np.float32)
    cv2.fillConvexPoly(m, np.round(near * 16).astype(np.int32), 1, cv2.LINE_AA, 4)
    img = warped * m[..., None] + img * (1 - m[..., None])
    ys, xs = np.nonzero(alpha > .5)
    s = np.s_[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return img[s], alpha[s]


def draw(img, rng, face, rim, x, y):
    """Put one coin on the frame, the way the game shows them. Returns its box (x1, y1, x2, y2)."""
    radius = float(np.clip(rng.lognormal(np.log(30), .45), 14, 75))
    if rng.random() < .07:  # a duplicated token: dark, with a bright outline
        face = face * .25
        cv2.circle(face, (N // 2, N // 2), N // 2 - 14,
                   (235, 40, 235) if rng.random() < .7 else (240, 240, 240), 12)
        rim = rim * .1
    c, a = coin(face, rim, radius, rng.uniform(-np.pi, np.pi), rng.uniform(.05, .95),
                rng.normal(0, .15))
    h, w = c.shape[:2]
    x1, y1 = int(x - w / 2), int(y - h / 2)
    if w < 6 or x1 < 0 or y1 < 0 or x1 + w > img.shape[1] or y1 + h > img.shape[0]:
        return None
    area = img[y1:y1 + h, x1:x1 + w]
    before = area.copy()
    c = c * rng.uniform(.6, 1.08) + rng.uniform(-12, 18)
    a = a * (1 if rng.random() < .75 else rng.uniform(.4, .95))  # tokens fade out as they expire
    if rng.random() < .5:
        c = cv2.GaussianBlur(c, (0, 0), rng.uniform(.4, 1.3))
    area[:] = np.clip(c * a[..., None] + area * (1 - a[..., None]), 0, 255)
    for _ in range(rng.poisson(5)):  # sparkles
        cv2.circle(img, (int(rng.normal(x, w / 2)), int(rng.normal(y, h / 2))),
                   int(rng.integers(1, 3)), (110, 235, 250), -1, cv2.LINE_AA)
    t = rng.random()
    if t < .22:  # something stands in front: put part of the old picture back
        cut = rng.uniform(.15, .45)
        side = rng.integers(3)
        s = (np.s_[int(h * (1 - cut)):, :] if side == 0 else
             np.s_[:, :int(w * cut)] if side == 1 else np.s_[:, int(w * (1 - cut)):])
        area[s] = np.roll(before, int(rng.integers(5, 40)), 1)[s]
    elif t < .4:
        text, at = f"+{rng.integers(2, 999)}", (x1 + int(rng.integers(-15, 15)), y1 + int(h * .7))
        scale = rng.uniform(.5, 1.1)
        cv2.putText(img, text, at, cv2.FONT_HERSHEY_DUPLEX, scale, (20, 20, 20), 4, cv2.LINE_AA)
        cv2.putText(img, text, at, cv2.FONT_HERSHEY_DUPLEX, scale,
                    [(250, 250, 250), (60, 60, 240), (240, 160, 60)][rng.integers(3)], 2, cv2.LINE_AA)
    return x1, y1, x1 + w, y1 + h


def bubble(img, rng, x, y):
    """A look-alike that is NOT a token: a see-through bubble with a bright rim. No label."""
    r = int(np.clip(rng.lognormal(np.log(26), .4), 8, 60))
    gold = rng.random() < .5
    color = np.array((60, 205, 240) if gold else (245, 205, 190), np.float32)
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1] / r
    d = np.hypot(yy, xx)
    a = np.clip(d, 0, 1) ** 4 * rng.uniform(.3, .75) + .08
    for angle in (-.75, 2.4):  # two reflections on opposite sides
        shine = np.exp(-(((xx - .7 * np.cos(angle)) ** 2 + (yy - .7 * np.sin(angle)) ** 2) / .03))
        a = np.maximum(a, shine * .9)
    a[d > 1] = 0
    x, y = int(x), int(y)
    if x < r or y < r or x + r >= img.shape[1] or y + r >= img.shape[0]:
        return
    area = img[y - r:y + r + 1, x - r:x + r + 1]
    area[:] = np.clip(color * a[..., None] + area * (1 - a[..., None]), 0, 255)


def number(img, rng, x, y):
    """Another look-alike: the "+176" that floats up when pollen is collected. No label."""
    text = "+" + str(int(10 ** rng.uniform(0, 3.3)))
    size, x, y = rng.uniform(.5, 2.4), int(x), int(y)
    color = [(255, 255, 255), (60, 90, 240), (240, 150, 70), (70, 200, 250)][int(rng.integers(4))]
    thick = max(2, int(size * 3))
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_DUPLEX, size, (25, 25, 25), thick * 2 + 1, cv2.LINE_AA)
    cv2.putText(img, text, (x, y), cv2.FONT_HERSHEY_DUPLEX, size, color, thick, cv2.LINE_AA)


def boxes(txt, w, h):
    out = []
    for line in txt.read_text().splitlines():
        x, y, bw, bh = (float(v) for v in line.split()[1:5])
        out.append(((x - bw / 2) * w, (y - bh / 2) * h, (x + bw / 2) * w, (y + bh / 2) * h))
    return out


def apart(b, others, gap=.15):
    for o in others:
        w = min(b[2], o[2]) - max(b[0], o[0])
        h = min(b[3], o[3]) - max(b[1], o[1])
        if w > 0 and h > 0 and w * h > gap * min((b[2] - b[0]) * (b[3] - b[1]),
                                                 (o[2] - o[0]) * (o[3] - o[1])):
            return False
    return True


def everything():
    return [(k, n) for k, tokens in KINDS.items() for n in tokens]


def make(frames, out, count, seed, per=(3, 7)):
    """Write `count` drawn frames. Returns [(picture, box, kind, name)] for scoring."""
    rng, tokens, order, made = np.random.default_rng(seed), everything(), [], []
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for n in range(count):
        src = frames[int(rng.integers(len(frames)))]
        img = cv2.imread(str(src))
        h, w = img.shape[:2]
        old, placed = boxes(src.with_suffix(".txt"), w, h), []
        for _ in range(rng.poisson(1.5)):
            x, y = rng.uniform(.03, .97) * w, rng.uniform(.2, .85) * h
            if apart((x - 40, y - 40, x + 40, y + 40), old, gap=0):
                bubble(img, rng, x, y)
        for _ in range(rng.poisson(1.5)):  # drawn before the tokens, so never on top of one
            x, y = rng.uniform(.05, .8) * w, rng.uniform(.25, .8) * h
            if apart((x, y - 60, x + 200, y + 10), old, gap=0):
                number(img, rng, x, y)
        for _ in range(int(rng.integers(*per))):
            if not order:
                order = [tokens[i] for i in rng.permutation(len(tokens))]
            kind, name = order.pop()
            face, rim = texture(kind, name, rng)
            for _ in range(12):
                x, y = rng.uniform(.03, .97) * w, rng.uniform(.12, .9) * h
                if placed and rng.random() < .3:  # tokens often lie in a heap
                    b = placed[int(rng.integers(len(placed)))]
                    side = 1 if rng.random() < .5 else -1
                    x = (b[0] + b[2]) / 2 + side * rng.uniform(.6, 1.1) * (b[2] - b[0])
                    y = (b[1] + b[3]) / 2 + rng.uniform(-.5, .5) * (b[3] - b[1])
                trial = (x - 45, y - 45, x + 45, y + 45)
                if in_field(x, y, w, h) and apart(trial, old) and apart(trial, placed, .6):
                    b = draw(img, rng, face, rim, x, y)
                    if b:
                        placed.append(b)
                        made.append((n, b, kind, name))
                    break
        cv2.imwrite(str(out / f"{n:05d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 92])
        (out / f"{n:05d}.txt").write_text("".join(
            f"0 {(a + c) / 2 / w:.6f} {(b + d) / 2 / h:.6f} {(c - a) / w:.6f} {(d - b) / h:.6f}\n"
            for a, b, c, d in old + placed))
    return made


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--count", type=int, default=900)
    a = ap.parse_args()
    train, _ = split(ROOT / "data" / "raw")
    made = make(train, OUT, a.count, seed=1)
    print(f"{len(made)} tokens of {len(everything())} types on {a.count} frames in {OUT}")


if __name__ == "__main__":
    main()
