"""Train the second AI (honeyloop/kinds.py), which sorts tokens into groups.

It learns only from drawn coins on our own field frames, new ones every time. The score that counts
is on real photos by other players, which it never sees while learning."""
import argparse
import re
import time

import cv2
import numpy as np
import torch
from torch.utils.data import DataLoader, Dataset

from honeyloop.config import ROOT
from honeyloop.kinds import GROUPS, Sorter, cut, network, tensor
from training import compose
from training.token_list import KINDS
from training.train import split

MODEL = ROOT / "models" / "kinds.pt"
COMMON = """Treat, Strawberry, Blueberry, Pineapple, Sunflower Seed, Gumdrops, Coconut, Snowflake,
Gingerbread Bear, Honeysuckle, Whirligig, Red Balloon, White Balloon, Pink Balloon, Black Balloon, Honey Gift"""
BOOST = """Haste, Focus, Melody, Red Boost, Blue Boost, White Boost, Honey Mark, Pollen Mark, Festive Mark,
Mark Surge, Rage, Inspire, Baby Love, Puppy Love, Tabby Love, Bear Morph, Flame Fuel"""
COMMON, BOOST = ({n.strip() for n in names.split(",")} for names in (COMMON, BOOST))
SHARE = {"rare": .28, "link": .12, "boost": .2, "ability": .15, "common": .16, "nothing": .09}
OFTEN = {"common": ("ability", "Honey Gift")}  # by far the most common coin in the game

# Real photos that show one clear token, and the group it belongs to.
PHOTOS = {"rare": """A_Bitterberry_token_ A_blue_extract_token A_gifted_diamond_egg_token
A_purple_potion_token A_super_smoothie_token A_tropical_drink_token A_turpentine_token AntPassToken Atomic_Treat_Token
BeequipToken1 BeequipToken2 Bloomshakertoken Box-O-Frogs_Token GiftedDiamondEgg_Token GiftedGoldEgg_Token
GiftedSilverEgg_Token Goldeggtoken LoadedDice_token MoonCharmToken Night_Bell_Token Red_extract_token_bss
Royaljellytoken SmoothDice_token StarEgg_Token Star_jelly_token Stinger_token Ticket_Planter_Token Tickettoken""",
          "common": """A_gingerbread_bear_token GumdropToken HoneysuckleToken Pineapple_Token Strawberry_token_
Sunflowerseedtoken Treat_token Whirligig_Token Coco_token""",
          "ability": "ScratchToken Summon_frog_ability_token Tornado_token Vicious_bee_impale_token",
          "boost": "TabbyLoveToken Puppy_Bee_Token Jelly_bean_token"}


def group(kind, name):
    if name == "Token Link":
        return "link"
    if name in COMMON:
        return "common"
    if kind == "ability":
        return "boost" if name in BOOST else "ability"
    return "rare"


def bean(rng):
    """A thrown jelly bean: a coin in one colour with a bean on it. The wiki has no flat picture."""
    n = compose.N
    light = np.array(cv2.cvtColor(np.uint8([[[rng.integers(180), rng.integers(10, 170), rng.integers(140, 245)]]]),
                                  cv2.COLOR_HSV2BGR)[0, 0], np.float32)
    face, turn = np.full((n, n, 3), light, np.float32), rng.uniform(0, 360)
    middle = (n // 2, n // 2 + 10)
    for grow, color in ((14, (25, 25, 25)), (0, tuple(float(v) for v in light * .72))):
        cv2.ellipse(face, middle, (78 + grow, 46 + grow), turn, 0, 360, color, -1, cv2.LINE_AA)
    cv2.ellipse(face, (n // 2, n // 2 - 8), (40, 8), turn, 0, 360, tuple(float(v) for v in light), -1, cv2.LINE_AA)
    return face, light


def types():
    out = {g: [] for g in GROUPS}
    for kind, tokens in KINDS.items():
        for name in tokens:
            out[group(kind, name)].append((kind, name))
    return out


class Drawn(Dataset):
    """Endless new coins. Picture number i is always the same, so a score can be repeated."""

    def __init__(self, frames, count, seed, keep=36):
        self.paths, self.count, self.seed, self.keep, self.frames = frames, count, seed, keep, None

    def __len__(self):
        return self.count

    def load(self):
        pick = np.random.default_rng(self.seed).permutation(len(self.paths))[:self.keep]
        self.frames, self.types = [], types()
        for i in pick:
            img = cv2.imread(str(self.paths[i]))
            self.frames.append((img, compose.boxes(self.paths[i].with_suffix(".txt"), img.shape[1], img.shape[0])))

    def __getitem__(self, i):
        if self.frames is None:
            self.load()
        rng = np.random.default_rng([self.seed, i])
        g = str(rng.choice(GROUPS, p=[SHARE[g] for g in GROUPS]))
        while True:
            img, old = self.frames[int(rng.integers(len(self.frames)))]
            h, w = img.shape[:2]
            x, y = int(rng.uniform(.1, .9) * w), int(rng.uniform(.2, .84) * h)
            r = 60 if g == "nothing" else 40
            if compose.apart((x - r, y - r, x + r, y + r), old, .05):
                break
        x1, y1 = max(0, x - 120), max(0, y - 120)
        area, x, y = img[y1:y + 120, x1:x + 120].copy(), x - x1, y - y1
        if g == "nothing":
            size, what = rng.uniform(16, 60), rng.random()
            if what < .35:
                compose.bubble(area, rng, x, y)
            elif what < .6:
                compose.number(area, rng, x - 40, y + 12)
            box = (x - size, y - size, x + size, y + size)
        else:
            kind, name = self.types[g][int(rng.integers(len(self.types[g])))]
            if g in OFTEN and rng.random() < .4:
                kind, name = OFTEN[g]
            face, rim = bean(rng) if g == "boost" and rng.random() < .08 else compose.texture(kind, name, rng)
            box = None
            while box is None:
                box = compose.draw(area, rng, face, rim, x, y)
            bw, bh = box[2] - box[0], box[3] - box[1]
            box = tuple(v + rng.normal(0, .05) * s for v, s in zip(box, (bw, bh, bw, bh)))
        c = cut(area, box, rng.uniform(.04, .2)).astype(np.float32)
        if rng.random() < .8:  # other light, other time of day
            c = c * rng.uniform(.65, 1.25) * rng.uniform(.9, 1.1, 3) + rng.uniform(-15, 15)
        return np.clip(c, 0, 255).astype(np.uint8), GROUPS.index(g)


def collate(items):
    return tensor([i[0] for i in items]), torch.tensor([i[1] for i in items])


def photos(sorter):
    """[(name, right group, answer)] for the real photos."""
    out = []
    for g, names in PHOTOS.items():
        for name in names.split():
            img = cv2.imread(str(ROOT / "data" / "photos" / (re.sub(r"\.png$", "", name) + ".png")))
            if img is not None:  # these are already cut out closely
                h, w = img.shape[:2]
                out.append((name, g, sorter(img, [(w * .1, h * .1, w * .9, h * .9)])[0]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--count", type=int, default=100000)
    ap.add_argument("--out", default=str(MODEL))
    a = ap.parse_args()
    torch.manual_seed(0)
    train, held = split(ROOT / "data" / "raw")
    dev, start = "cuda" if torch.cuda.is_available() else "cpu", time.time()
    batches = DataLoader(Drawn(train, a.count, 1), 128, num_workers=4, collate_fn=collate)
    net = network(pretrained=True).to(dev)
    opt = torch.optim.AdamW(net.parameters(), 1.5e-3, weight_decay=.02)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, 1.5e-3, total_steps=len(batches))
    loss_of = torch.nn.CrossEntropyLoss(label_smoothing=.05)
    net.train()
    for n, (x, y) in enumerate(batches):
        loss = loss_of(net(x.to(dev)), y.to(dev))
        opt.zero_grad()
        loss.backward()
        opt.step()
        plan.step()
        if n % 50 == 0:
            print(f"{n}/{len(batches)} loss {loss.item():.3f}  {time.time() - start:.0f} s", flush=True)
    torch.save({k: v.half() if v.is_floating_point() else v for k, v in net.state_dict().items()}, a.out)
    check(Sorter(a.out), held)


def check(sorter, held):
    data = Drawn(held, 1500, 99)
    right = {g: [0, 0, 0] for g in GROUPS}  # all, right, unsure
    for i in range(len(data)):
        c, g = data[i]
        said = sorter(c, [(10, 10, 86, 86)])[0]
        r = right[GROUPS[g]]
        r[0], r[1], r[2] = r[0] + 1, r[1] + (said == GROUPS[g]), r[2] + (said == "token")
    print("drawn, on scenes it never saw:")
    for g, (n, ok, unsure) in right.items():
        print(f"  {g:8} {ok / n:4.0%} right, {unsure / n:4.0%} unsure, {(n - ok - unsure) / n:4.0%} wrong")
    real = photos(sorter)
    print(f"real photos: {sum(g == s for _, g, s in real)} of {len(real)} right, "
          f"{sum(s == 'token' for *_, s in real)} unsure")
    print("  wrong:", ", ".join(f"{n} -> {s}" for n, g, s in real if s not in (g, "token")))


if __name__ == "__main__":
    main()
