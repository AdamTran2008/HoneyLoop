import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = ROOT / "settings.json"


def load(path=ROOT / "config.toml", settings=SETTINGS):
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    if settings and Path(settings).exists():
        for section, values in json.loads(Path(settings).read_text("utf-8")).items():
            if isinstance(cfg.get(section), dict):
                cfg[section].update({k: v for k, v in values.items() if k in cfg[section]})
    return cfg


def save(cfg, sections=("account", "quests", "plan", "hive"), settings=SETTINGS):
    Path(settings).write_text(json.dumps({s: cfg[s] for s in sections}, indent=2), "utf-8")
