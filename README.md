# HoneyLoop

![The Home page: a mountain with all 17 fields, and a bee that shows where HoneyLoop is](docs/home.png)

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
- **Rare drops and Token Links first.** A second small network sorts each coin it sees into rare,
  Token Link, boost, ability or common. When it isn't sure, the coin counts as an ordinary one.
- **Finishes a field first.** It stays until every objective that field serves is done.
- **Doesn't throw away pollen.** It walks home, and respawns only when lost or empty.
- **Looks at the ground.** On arrival it learns the field's colours. It ignores tokens beside the field,
  corrects its position from the picture and walks back when it is pushed out.
- **Starts every trip at the same spot.** The side of the ramp stops it, so boosts can't shift the route.
- **Measures distance while walking.** It reads haste, Bear Morph and other speed boosts from the screen,
  so they don't make it overshoot.
- **Picks a hive for you.** At the start it claims a free hive, or uses the one you have.
- **Takes the fastest way.** 25 discovered types of bees unlock the red cannon. HoneyLoop reads that
  number and uses the cannon wherever it beats walking. A cannon route that goes wrong is walked.
- **Tells you why.** Home shows where it goes, the reason, and what comes next. You can click a
  field to farm it on the next trip. Every session is also kept in `logs/`.
- **Works without the red cannon.** All 17 fields have a route on foot. A field it can't
  reach twice is skipped for the session.
- **Remembers your choices.** Everything is saved as you click, and whole setups can be named
  and swapped.

## Setup (Windows, Python 3.12, NVIDIA GPU)

    python -m venv .venv
    .venv\Scripts\activate
    pip install torch torchvision --index-url https://download.pytorch.org/whl/cu126
    pip install -r requirements.txt
    python -m honeyloop.shortcut

The last line puts a HoneyLoop icon on your desktop and in the Start menu. Open it, join the game
and press F1. F2 pauses, F3 stops. Choose fields, quest givers, jobs and planters in the tabs.
Anything that costs items or honey is off until you switch it on.

### Discord messages (optional)

In your own Discord server open Server Settings, Integrations, Webhooks, New Webhook, Copy Webhook
URL. Paste it in HoneyLoop under Settings, Discord. You get a message when it starts, stops, gets
knocked out, beats a boss or hands in a quest, and a regular report with a picture of the game.
The link stays in `discord.json` on your computer, outside git and saved setups. Anyone who has it
can post in that channel.

To control HoneyLoop from Discord as well, make a bot of your own:

1. On <https://discord.com/developers/applications> choose New Application, then open **Bot**.
2. Switch on **Message Content Intent**, press Reset Token and copy the token. It works like a
   password: never share it.
3. Under **OAuth2**, tick `bot`, then View Channels and Read Message History. Open the link it
   makes and add the bot to your server.
4. In HoneyLoop, connect the webhook first, then paste the token below it.

Then type `!status`, `!picture`, `!start`, `!stop`, `!pause`, `!resume` or `!help` in the webhook's
channel. Only the bot's owner is listened to. HoneyLoop has to be open for `!start` to work.

### Reconnecting, hopping and alts

Under Settings, Server and mode:

- **Reconnect** joins again after a disconnect or crash, a private server first if you gave its link.
- **Vic hop** and **Mondo hop** look for the boss in other public servers and farm in between.
- **Alt account** makes this copy follow the field your main account is in. The main posts it to
  Discord; the alt reads it with the bot. Each account needs its own computer, because HoneyLoop
  uses the real mouse and keyboard.

### Hatching

Under Hive you can let it use Royal Jelly until enough bees have your colour. **This can't be
undone**, so it is off until you switch it on. It never replaces gifted, mythic or event bees, or a
bee it can't read, and stops for the session at anything unexpected.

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

### Sorting coins

`models/kinds.pt` is a MobileNetV3-small that sorts the found coins into groups. It learned only from
drawn coins (`python -m training.kinds`), so these checks on real pictures matter most:

- Other players' photos of rare drops: 19 of 28 recognised as rare.
- 1,079 coins from HoneyLoop's own recordings: 4 wrongly called rare.

How sure it must be (80% for rare) was chosen on these same pictures, so expect a little less in
new ones.

## Status

"Live" means seen working in the real game. "Built" means the code and its unit tests exist, but
it hasn't been seen working in the real game yet.

| Feature | Status |
|---|---|
| Token detection | live |
| Staying in the field by looking at the ground | live for most of an hour in Pepper, Pine Tree and Pineapple; drifted into Pumpkin and Cactus from Pine Tree; since a stricter colour limit and a fence at the edge, 15 minutes in Pepper and Pine Tree without leaving; reading the game's own messages is built |
| Claiming a hive and correcting a wrong hive number | live |
| Reading move speed, bees and other stats | live |
| Reading quests, also half-finished ones | live |
| Walking without the red cannon | live: Sunflower, Dandelion, Mushroom, Clover, Blue Flower, Strawberry, Bamboo, Spider, Pumpkin; other fields built |
| Black, Mother, Science and Panda Bear | live |
| Polar Bear | live |
| Spirit Bear | walk and quest reading live, handing in built; pollen and goo tasks, no Wind Shrine donations |
| Farming on where a bug was just killed | live |
| Reads a prompt before pressing E, so it can't send trade requests | live |
| Brown Bear, Bucko Bee, Riley Bee | quests read live; visiting them built |
| Bug runs: Ladybugs, Rhino Beetles, Spider, Werewolf, Mantises at Pine Tree | live |
| Other bugs | built |
| Mondo Chick | live: goes there, fights, notices a knock-out; a kill not seen yet |
| Vicious Bee, Commando Chick, Tunnel Bear | built |
| Wealth Clock | live |
| Ant Pass dispenser, Red and Blue Field Booster | live |
| Blueberry and Strawberry Dispenser | live |
| Other dispensers, Memory Match | built |
| Interrupting gathering for a job | live (Mondo Chick) |
| Turning to find a free hive | live |
| Joining another server when all hives are taken | built |
| Red cannon routes, chosen from your discovered bee types | live: Pine Tree, Pineapple, Pumpkin, Clover, Polar Bear, Blue Booster; others built |
| Boosters only for quests, then farming the boosted field | live |
| Looking for a planter that is already placed | live |
| Harvesting your own planter when farming brings you past it | built |
| Going for rare drops and Token Links first | live; how often it is right in the game isn't measured |
| Drawn pages for everything but Settings (needs Edge's engine, part of Windows 11) | checked in the real window; plain pages otherwise |
| Planters | placing and harvesting live |
| Sprinklers | live; other hotbar items built |
| Discord messages and control | built; checked against Discord's servers, not in a real channel |
| Reconnecting after a crash, and starting with the game closed | live |
| Reading every bee in the hive | live |
| Hatching with Royal Jelly | built |
| Vic hop, Mondo hop | changing servers and searching the fields at night seen live; no Vicious Bee found yet |
| Alt accounts | built |
| Graphics quality | read from Roblox's settings; advice only |
| Ant Challenge: dodges mowers and ants, plays until ant quests are done, can buy passes with tickets, keeps your old amulet | experimental: finished a 10 million Ant Field quest live, about 260,000 pollen a pass on the hive it was tested with |
| Goo quests, with gumdrops from a hotbar slot you choose | built |
| Using boosters, clocks and dispensers because a quest asks for it | built |
| Honey a minute measured for each field | built |
| Beesmas machines: Stockings, Feast, Gingerbread House, Snow Machine, Candles, Samovar, Lid Art | all seven routes: live; the Gingerbread House used live, the others are still locked on the test account |
| Event quests: asking for them once a day and handing them in | live |
| Robo Bear Challenge, blooms | not built |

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

The headings use the Fredoka font (SIL Open Font License, `honeyloop/ui/fonts/OFL.txt`).
