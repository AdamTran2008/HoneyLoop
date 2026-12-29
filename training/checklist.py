"""Write docs/tokens.md: every token in the game and how well the installed model finds it."""
import json

from honeyloop.config import ROOT
from training.token_list import KINDS

TITLES = {"ability": "Ability tokens (from bees)", "item": "Item tokens (teal coins)",
          "beequip": "Beequips (orange coins)", "sticker": "Stickers (pink petal coins)"}


def main():
    scores = json.loads((ROOT / "runs" / "rare.json").read_text())
    drawn, photos = scores["drawn"], scores["photos"]
    out = ["# Token checklist", "",
           "Made by `python -m training.checklist`. Names come from the Bee Swarm Simulator Wiki (CC BY-SA).",
           "",
           "HoneyLoop looks for the coin, not its name, so new tokens in the same style can work too.",
           "**Found** is the share of *drawn* test coins the AI saw, on backgrounds it never trained on. "
           "There are only a few tries per token, so read it as a hint and not an exact score. "
           "Drawn coins are easier than the real game.", "",
           f"- Drawn test coins, all {len(drawn)} types: **{sum(drawn.values()) / len(drawn):.0%}** found",
           f"- Real photos by other players, {len(photos)} rare tokens: "
           f"**{sum(photos.values()) / len(photos):.0%}** found", ""]
    for kind, tokens in KINDS.items():
        out += [f"## {TITLES[kind]}: {len(tokens)}", ""]
        if kind in ("beequip", "sticker"):
            out += ["A sample: there are many more, but they all use the same coin.", ""]
        out += ["| Token | Comes from | Found |", "|---|---|---|"]
        for name, (_, source) in tokens.items():
            v = drawn.get(f"{kind}/{name}")
            out.append(f"| {name.replace('Hivesticker ', '')} | {source} | {'not tested' if v is None else f'{v:.0%}'} |")
        out.append("")
    (ROOT / "docs" / "tokens.md").write_text("\n".join(out), encoding="utf-8")
    print(sum(map(len, KINDS.values())), "tokens listed")


if __name__ == "__main__":
    main()
