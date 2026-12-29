"""Score a detector on tokens the account does not have. Neither set below is used for training.

photos: other players' in-game photos from the wiki, pasted on our held-out frames. Real pixels.
drawn : coins drawn by compose.py on held-out frames, every token type several times."""
import argparse
import json
from collections import defaultdict

import cv2
import numpy as np

from honeyloop.config import ROOT, load
from honeyloop.detector import Detector, in_field
from training import compose
from training.train import split

PHOTOS = ROOT / "data" / "photos"
CLEAR = """A_Bitterberry_token_ A_blue_extract_token A_gifted_diamond_egg_token A_gingerbread_bear_token
A_purple_potion_token A_super_smoothie_token A_tropical_drink_token A_turpentine_token AntPassToken
Atomic_Treat_Token BeequipToken1 BeequipToken2 Bloomshakertoken BottleCapToken Box-O-Frogs_Token Coco_token
Dupe_red_bomb_token Fireflies-glitter-token GiftedDiamondEgg_Token GiftedGoldEgg_Token GiftedSilverEgg_Token
Goldeggtoken GumdropToken HoneysuckleToken Jelly_bean_token LoadedDice_token Marshbeetoken MoonCharmToken
Night_Bell_Token Pineapple_Token Puppy_Bee_Token Rainbow_Sticker_Token Red_extract_token_bss Royaljellytoken
ScratchToken SmoothDice_token StarEgg_Token Star_jelly_token Stinger_token Strawberry_token_
Summon_frog_ability_token Sunflowerseedtoken TabbyLoveToken The_Happy_Token Tickettoken Ticket_Planter_Token
Tornado_token Treat_token Vicious_bee_impale_token Whirligig_Token Digital_Bee`s_Duplicate_Token_MMM1
Marshmallow_Bee_Token""".split()


def photos(det, frames, tries=4):
    """Share of photos found, each on `tries` different backgrounds and sizes."""
    rng, hits = np.random.default_rng(5), {}
    for name in CLEAR:
        p = next((q for q in PHOTOS.glob("*.png") if q.stem.strip(".") == name.strip(".")), None)
        if not p:
            continue
        crop, n = cv2.imread(str(p)), 0
        for size in np.linspace(60, 130, tries):
            img = cv2.imread(str(frames[int(rng.integers(len(frames)))]))
            h, w = img.shape[:2]
            c = cv2.resize(crop, None, fx=(k := size / max(crop.shape[:2])), fy=k,
                           interpolation=cv2.INTER_AREA)
            while True:
                x, y = int(rng.uniform(.1, .85) * w), int(rng.uniform(.2, .75) * h)
                if in_field(x, y, w, h):
                    break
            img[y:y + c.shape[0], x:x + c.shape[1]] = c
            cx, cy = x + c.shape[1] / 2, y + c.shape[0] / 2
            n += any(abs(d.x - cx) < size * .35 and abs(d.y - cy) < size * .35 for d in det(img))
        hits[name] = n / tries
    return hits


def drawn(det, frames, count=150):
    out, hits = ROOT / "data" / "drawn-check", defaultdict(list)
    made = defaultdict(list)
    for n, *rest in compose.make(frames, out, count, seed=77):
        made[n].append(rest)
    for n, items in made.items():
        found = det(cv2.imread(str(out / f"{n:05d}.jpg")))
        for (x1, y1, x2, y2), kind, name in items:
            hits[kind, name].append(any(x1 < d.x < x2 and y1 < d.y < y2 for d in found))
    return {k: float(np.mean(v)) for k, v in hits.items()}


def main():
    cfg = load()["detect"]
    ap = argparse.ArgumentParser()
    ap.add_argument("model", nargs="?", default=str(ROOT / cfg["model"]))
    a = ap.parse_args()
    _, held_out = split(ROOT / "data" / "raw")
    det = Detector(a.model, cfg["confidence"], cfg["imgsz"])
    p, d = photos(det, held_out), drawn(det, held_out)
    print(f"photos {np.mean(list(p.values())):.3f} ({len(p)} photos)   "
          f"drawn {np.mean(list(d.values())):.3f} ({len(d)} types)")
    print("photos missed at least half the time:", [k for k, v in p.items() if v <= .5])
    print("weakest drawn:", [(k[1], round(v, 2)) for k, v in sorted(d.items(), key=lambda i: i[1])[:15]])
    (ROOT / "runs" / "rare.json").write_text(json.dumps(
        {"photos": p, "drawn": {f"{k}/{n}": v for (k, n), v in d.items()}}, indent=1))


if __name__ == "__main__":
    main()
