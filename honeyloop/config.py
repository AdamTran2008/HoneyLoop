import copy
import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SETTINGS = ROOT / "settings.json"
SETUPS = ROOT / "setups"
# Everything the app can change. Each choice is saved the moment it is made.
SECTIONS = ("account", "auto", "quests", "jobs", "sprinkler", "planters", "hotbar", "plan", "hive",
            "discord", "server", "mode")


def _merge(cfg, saved):
    """Unknown or wrongly typed values are ignored, so an old file can't break a new version."""
    for section, values in saved.items():
        if section in SECTIONS and isinstance(cfg.get(section), dict) and isinstance(values, dict):
            for k, v in values.items():
                old = cfg[section].get(k)
                number = isinstance(old, (int, float)) and not isinstance(old, bool)
                if k in cfg[section] and (type(v) is type(old) or
                                          number and type(v) in (int, float)):
                    cfg[section][k] = v
    return cfg


def _read(path):
    try:
        data = json.loads(Path(path).read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, data):
    """Write to a second file first: a crash half-way must not lose anyone's choices."""
    path = Path(path)
    path.parent.mkdir(exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), "utf-8")
    temp.replace(path)


def load(path=ROOT / "config.toml", settings=SETTINGS):
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    return _merge(cfg, _read(settings)) if settings else cfg


def save(cfg, settings=SETTINGS):
    _write(settings, {s: cfg[s] for s in SECTIONS})


# --- named setups ---------------------------------------------------------------------
def setups(folder=None):
    return sorted((p.stem for p in Path(folder or SETUPS).glob("*.json")), key=str.lower)


def _setup_file(name, folder):
    name = re.sub(r"[^\w \-]", "", name).strip()[:40]
    if not name:
        raise ValueError("Give the setup a name with letters or numbers")
    return Path(folder or SETUPS) / f"{name}.json"


def save_setup(cfg, name, folder=None):
    path = _setup_file(name, folder)
    _write(path, {s: cfg[s] for s in SECTIONS})
    return path.stem


def load_setup(cfg, name, folder=None):
    """The setup's choices on top of cfg. What the account is stays as it is: that is read
    from the game, and an old setup would bring back an old move speed or bee count."""
    saved = _read(_setup_file(name, folder))
    saved.pop("account", None)
    return _merge(copy.deepcopy(cfg), saved)


def delete_setup(name, folder=None):
    _setup_file(name, folder).unlink(missing_ok=True)
