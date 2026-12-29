# HoneyLoop

A Bee Swarm Simulator macro that looks at the screen. A small neural network finds tokens,
a scoring function picks one, and the bot walks to it.

It reads pixels and sends normal keyboard and mouse input. It never injects into Roblox or
reads its memory. Automating a game can still carry account risk; use it at your own.

> **Early version.** The main loop works in the live game: claiming a hive, reading stats and
> quests, walking, gathering with the AI, bug runs and making honey. Several jobs are built but
> haven't been seen working live yet, and no long unattended run has been done. See [Status](#status).

## What it does differently

- **Sets itself up.** It reads your move speed, bees and hive number from the game and keeps
  checking them. A new value is used only after two equal readings, and any of them can be set by hand.
- **Quests you already started.** "Couldn't read the quest" is kept separate from "no quest",
  so it never asks for the same quest over and over. You choose which bear comes first.
- **Knows tokens you don't own.** The AI was also trained on drawn versions of 169 token types.
  See [the checklist](docs/tokens.md).
- **Finishes a field first.** It stays until every objective that field serves is done.
- **Doesn't throw away pollen.** It walks home, and respawns only when lost or empty.
- **Measures distance while walking.** It reads haste, Bear Morph and other speed boosts from the screen,
  so they don't make it overshoot.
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

### Discord messages (optional)

In your own Discord server open Server Settings, Integrations, Webhooks, New Webhook, Copy Webhook
URL. Paste it in HoneyLoop under Settings, Discord. You get a message when it starts, stops, gets
knocked out, beats a boss or hands in a quest, and a regular report with a picture of the game.
It only sends; it can't be controlled from Discord. The link stays in `discord.json` on your
computer, outside git and saved setups. Anyone who has it can post in that channel.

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

"Live" means seen working in the real game. "Built" means the code and its unit tests exist, but
it hasn't been seen working in the real game yet.

| Feature | Status |
|---|---|
| Token detection, staying in the field | live |
| Claiming a hive and correcting a wrong hive number | live |
| Reading move speed, bees and other stats | live |
| Reading quests, also half-finished ones | live |
| Walking without the red cannon | live: Sunflower, Dandelion, Mushroom, Clover, Blue Flower, Strawberry, Bamboo, Spider, Pumpkin; other fields built |
| Black, Mother, Science and Panda Bear | live |
| Brown Bear, Polar Bear, Bucko Bee, Riley Bee | quests read live; visiting them built |
| Bug runs: Ladybugs, Rhino Beetles, Spider, Werewolf | live |
| Other bugs | built |
| Mondo Chick | live: goes there, fights, notices a knock-out; a kill not seen yet |
| Vicious Bee, Commando Chick, Tunnel Bear | built |
| Wealth Clock | live |
| Other dispensers, boosters, Memory Match | built |
| Interrupting gathering for a job | live (Mondo Chick) |
| Planters | placing live; harvesting built |
| Sprinklers | live; other hotbar items built |
| Hive colour planner | advice only; doesn't hatch for you |
| Discord reports | built |
| Automatic hatching and jelly, reconnect | planned |
| Blooms, goo quests, Vic Hop, Mondo Hop, RBC, alt accounts | planned |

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
