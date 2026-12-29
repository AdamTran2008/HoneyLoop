# HoneyLoop

A Bee Swarm Simulator macro that looks at the screen. A small neural network finds tokens,
a scoring function picks one, and the bot walks to it.

It reads pixels and sends normal keyboard and mouse input. It never injects into Roblox or
reads its memory. Automating a game can still carry account risk; use it at your own.

> **Early version.** Checked in the live game so far: claiming a hive, reading your move speed
> and quest log, walking to five fields and back, gathering with the AI,
> making honey, talking to Black Bear, and recovering when lost. No long unattended run yet.

## What it does differently

- **Sets itself up.** It reads your move speed, bees and hive number from the game and keeps
  checking them. A new value is used only after two equal readings, and any of them can be set by hand.
- **Quests you already started.** "Couldn't read the quest" is kept separate from "no quest",
  so it never asks for the same quest over and over. You choose which bear comes first.
- **Knows tokens you don't own.** The AI was also trained on drawn versions of 169 token types.
  See [the checklist](docs/tokens.md).
- **Finishes a field first.** It stays until every objective that field serves is done.
- **Doesn't throw away pollen.** It walks home, and respawns only when lost or empty.
- **Measures distance while walking.** It reads your haste stacks, so speed boosts don't make it
  overshoot.
- **Picks a hive for you.** At the start it claims a free hive, or uses the one you have.
- **Works without the red cannon.** All 17 fields have a route on foot. A field it can't
  reach twice is skipped for the session.
- **Remembers your choices.** Everything is saved as you click, and whole setups can be named
  and swapped.

## Setup (Windows, Python 3.12, NVIDIA GPU)

    python -m venv .venv
    .venv\Scripts\activate
    pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
    pip install -r requirements.txt

Then open `HoneyLoop.bat`, join the game and press F1. F2 pauses, F3 stops. Choose fields, quest
givers, jobs and planters in the tabs. Anything that costs items or honey is off until you
switch it on.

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

For tokens your account can't show you, train on drawn ones as well:

    python -m training.art                 # download the token pictures (kept out of git)
    python -m training.compose             # draw them as 3D coins on your screenshots
    python -m training.train --drawn --start models/best.pt --out runs/new.pt
    python -m training.rare runs/new.pt    # score it on tokens it can't have seen in your game
    python -m training.checklist           # rewrite docs/tokens.md

Current model: 189 real training images plus 850 drawn ones. Checked on 62 real images from two
sessions it never trained on, at the 50% confidence the app uses:

| | Before drawn tokens | Now |
|---|---|---|
| Real screenshots: tokens found / correct | 74% / 95% | 77% / 95% |
| Other players' photos of 52 rare tokens: found | 17% | 76% |

The "before" numbers in the first row use that model's own setting of 45%. The labels of the real
images were corrected with help from a newer model, which may favour the current one a little.

## Status

| Feature | Status |
|---|---|
| Token detection, staying in the field | works live |
| Reading quests, also half-finished ones | works live |
| Hive selection | works live (hives 2, 4 and 5 tested); tries another if one fails |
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
