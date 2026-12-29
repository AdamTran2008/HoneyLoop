# HoneyLoop

A Bee Swarm Simulator macro that looks at the screen. A small neural network finds tokens,
a scoring function picks one, and the bot walks to it.

It reads pixels and sends normal keyboard and mouse input. It never injects into Roblox or
reads its memory. Automating a game can still carry account risk; use it at your own.

> **Early version.** Checked in the live game so far: claiming a hive, reading your move speed
> and quest log, walking to five fields and back, gathering with the AI,
> making honey, talking to Black Bear, and recovering when lost. No long unattended run yet.

## What it does differently

- **Quests you already started.** "Couldn't read the quest" is kept separate from "no quest",
  so it never asks for the same quest over and over.
- **Finishes a field first.** It stays until every objective that field serves is done.
- **Doesn't throw away pollen.** It walks home, and respawns only when lost or empty.
- **Measures distance while walking.** It reads your haste stacks, so speed boosts don't make it
  overshoot.
- **Picks a hive for you.** At the start it claims a free hive, or uses the one you have.
- **Works without the red cannon.** All 17 fields have a route on foot. A field it can't
  reach twice is skipped for the session.

## Setup (Windows, Python 3.12, NVIDIA GPU)

    python -m venv .venv
    .venv\Scripts\activate
    pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
    pip install -r requirements.txt

Then open `HoneyLoop.bat`, join the game and press F1. F2 pauses, F3 stops. The hive slot and
move speed are filled in automatically. Set your bee count and quest givers in **Settings**.

## The AI model

`models/best.pt` is included, so there is nothing to train. It finds ability, honey and item
tokens with a YOLO11n network trained on HoneyLoop's own screenshots. Training lives outside
the app, in `training/`:

    python -m training.collect             # 1. record screenshots while you play
    python -m training.label               # 2. draw a box around every token
    python -m training.propose make        # or let the current model propose boxes...
    python -m training.propose accept --reject 3,17   # ...and reject the wrong ones
    python -m training.train               # 3. train
    python -m honeyloop.bot --watch        # 4. see what it sees

Current model: 122 training images, checked on 62 images from two sessions it never saw.
Precision 0.81, recall 0.88, mAP50 0.89. Most labels were proposed by an earlier model and then
reviewed, so tokens that model missed can be missing from the labels too, which makes recall
look a little better than it is.

## Status

| Feature | Status |
|---|---|
| Token detection, staying in the field | works live |
| Reading quests, also half-finished ones | works live |
| Hive selection | works live for hives 4 and 5; hive 2 failed once (it now retries another) |
| Move speed, haste, making honey | works live |
| Walking without the red cannon, there and back | live: Sunflower, Dandelion, Mushroom, Clover, Blue Flower; other fields not yet |
| Black Bear, including his 75 story quests | works live |
| Brown, Polar, Bucko and Riley pollen objectives | read live; visiting them not verified |
| Hive colour planner | built (advice only) |
| Automatic hatching and jelly | planned |
| Monster kills, blooms, goo quests | planned |
| Reconnect, Discord reports | planned |
| Dispensers, field boosts, planters, Memory Match | planned |
| Vic Hop, Mondo Hop, RBC, alt accounts | planned |

## Tests

    python -m pytest
    python -m training.smoke

The smoke test trains on generated shapes. It checks the pipeline, not real-game accuracy.

## Credits and license

GPL-3.0, see `LICENSE`. Routes, quest data, UI templates and pixel offsets in `honeyloop/data`
and `honeyloop/vision.py` come from [Natro Macro](https://github.com/NatroTeam/NatroMacro)
(GPL-3.0) v1.1.2, converted by `tools/import_natro.py` on 2026-12-28. The layout of the window
is inspired by Revolution Macro; none of its code, images or models are used. Training uses
[Ultralytics](https://github.com/ultralytics/ultralytics) (AGPL-3.0).

Story quest titles come from the [Bee Swarm Simulator Wiki](https://bee-swarm-simulator.fandom.com/wiki/Quests).

`BeeSwarmMacro.ahk` is the original fixed-pattern version, kept for comparison.
