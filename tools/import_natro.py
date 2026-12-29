"""Convert Natro Macro (GPL-3.0) routes and UI templates to HoneyLoop data.

    python tools/import_natro.py <folder containing START.bat>

Strict on purpose: a route with any line we don't fully understand is reported and skipped.
"""
import base64
import json
import re
import shutil
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "honeyloop" / "data"
KEY = {"fwdkey": "w", "backkey": "s", "leftkey": "a", "rightkey": "d", "sc_space": "space",
       "sc_e": "e", "space": "space", "e": "e", "rotleft": "rotleft", "rotright": "rotright",
       "w": "w", "a": "a", "s": "s", "d": "d",
       # looking up or down and zooming doesn't change where a route leads
       "rotup": "", "rotdown": "", "zoomin": "", "zoomout": ""}


class Unsupported(Exception):
    pass


def statement(line):
    m = re.fullmatch(r"nm_goto(ramp|cannon)\(\)", line, re.I)
    if m:
        return [[m[1].lower()]]
    m = re.fullmatch(r"nm_walk\(\s*([\d.]+)\s*,\s*(\w+)\s*(?:,\s*(\w+)\s*)?\)", line, re.I)
    if m:
        keys = [KEY.get(k.lower()) for k in m.groups()[1:] if k]
        if None in keys:
            raise Unsupported(line)
        return [["walk", float(m[1]), keys]]
    m = re.fullmatch(r"walk\(\s*([\d.]+)\s*\)", line, re.I)
    if m:
        return [["travel", float(m[1])]]
    m = re.fullmatch(r"(?:hyper)?sleep[\s(]\s*(\d+)\s*\)?", line, re.I)
    if m:
        return [["sleep", int(m[1]) / 1000]]
    m = re.fullmatch(r"send(?:input)?\s*\(?\s*(\".*\")\s*\)?", line, re.I)
    if m:
        text, ops, end = m[1].replace('"', " "), [], 0
        for t in re.finditer(r"\{\s*(\w+)\s*(\w+)?\s*\}", text):
            if text[end:t.start()].strip():
                raise Unsupported(line)
            end = t.end()
            key, arg = KEY.get(t[1].lower()), (t[2] or "1").lower()
            if key is None:
                raise Unsupported(line)
            if not key:
                continue
            if arg in ("up", "down"):
                ops.append([arg, key])
            elif arg.isdigit():
                ops.append(["tap", key, int(arg)])
            else:
                raise Unsupported(line)
        if text[end:].strip() or not end:
            raise Unsupported(line)
        return ops
    raise Unsupported(line)


def condition(text):
    """'(HiveBees < 25) || (MoveMethod = "Walk")' -> [["bees","<",25],["method","=","walk"]] (OR)"""
    out = []
    for part in text.split("||"):
        m = re.fullmatch(r'[\s(]*(HiveBees|MoveMethod)\s*(<=|>=|<|>|=)\s*"?(\w+)"?[\s)]*', part, re.I)
        if not m:
            raise Unsupported("if " + text)
        bees = m[1].lower() == "hivebees"
        out.append(["bees" if bees else "method", m[2], int(m[3]) if bees else m[3].lower()])
    return out


def tokens(source):
    """Lines, with structural braces and comma-joined calls split onto their own lines."""
    out = []
    for raw in source.splitlines():
        line = re.sub(r"(^|\s);.*$", "", raw).strip()
        line = re.sub(r"(?<=\))\s*,\s*(?=\w+\()", "\n", line)
        quoted, buf = False, ""
        for c in line:
            quoted ^= c == '"'
            buf += f"\n{c}\n" if c in "{}" and not quoted else c
        out += [t.strip() for t in buf.split("\n") if t.strip()]
    return out


def parse_route(source):
    """-> list of operations, with nested ["if", cond, then, else] and ["hive", cases]."""
    toks, pos = tokens(source), 0

    def peek():
        return toks[pos] if pos < len(toks) else ""

    def block():
        nonlocal pos
        if peek() != "{":
            raise Unsupported("expected { near " + peek())
        pos += 1
        start = pos
        try:
            ops = body()
            if peek() != "}":
                raise Unsupported("unclosed {")
            pos += 1
            return ops
        except Unsupported as e:  # keep the route; only this branch becomes unusable
            pos, depth = start, 1
            while depth:
                if pos >= len(toks):
                    raise
                depth += (toks[pos] == "{") - (toks[pos] == "}")
                pos += 1
            return [["unsupported", str(e)]]

    def body():
        nonlocal pos
        ops = []
        while pos < len(toks) and peek() != "}" and not re.fullmatch(
                r"(case \d+|default):", peek(), re.I):
            line = peek()
            pos += 1
            if m := re.fullmatch(r"if\b(.*)", line, re.I):
                cond, then, other = condition(m[1].strip()), block(), []
                if peek().lower() == "else":
                    pos += 1
                    other = block()
                ops.append(["if", cond, then, other])
            elif m := re.fullmatch(r"loop (\d+)", line, re.I):
                ops += block() * int(m[1]) if peek() == "{" else [None]
            elif re.fullmatch(r"switch HiveSlot", line, re.I):
                if peek() != "{":
                    raise Unsupported(line)
                pos += 1
                cases = {}
                while m := re.fullmatch(r"(?:case (\d+)|default):", peek(), re.I):
                    pos += 1
                    cases[m[1] or "default"] = body()
                if peek() != "}" or "default" not in cases:
                    raise Unsupported("odd switch")
                pos += 1
                ops.append(["hive", cases])
            else:
                ops += statement(line)
            if None in ops:
                raise Unsupported(line)
        return ops

    ops = body()
    if pos != len(toks):
        raise Unsupported("unbalanced } near " + peek())
    return ops


def main(root):
    routes, skipped = {}, {}
    ours = Path(__file__).parent / "routes"
    for f in sorted((root / "paths").glob("*.ahk")) + sorted(ours.glob("*.ahk")):
        kind, _, place = f.stem.partition("-")
        if kind not in ("gtf", "wf", "gtq", "gtc", "gtb", "gtp", "gtm"):
            continue
        try:
            routes.setdefault(kind, {})[place.lower()] = parse_route(f.read_text("utf-8-sig"))
        except Unsupported as e:
            skipped[f.stem] = str(e)
    img = OUT / "img"
    img.mkdir(parents=True, exist_ok=True)
    assets = root / "nm_image_assets"
    shutil.copy(assets / "e_button.png", img / "e_button.png")
    want = {"redcannon", "makehoney", "collectpollen", "claimhive", "toppollen", "dialog"}
    for f in assets.glob("*/bitmaps.ahk"):
        for name, data in re.findall(r'bitmaps\["(\w+)"\]\s*:=\s*Gdip_BitmapFromBase64\("([^"]+)"\)',
                                     f.read_text("utf-8-sig")):
            if name in want:
                (img / f"bm_{name}.png").write_bytes(base64.b64decode(data))
    (OUT / "natro.json").write_text(json.dumps(
        {"source": "Natro Macro v1.1.2, GPL-3.0, https://github.com/NatroTeam/NatroMacro",
         "routes": routes}, indent=1))
    print({k: len(v) for k, v in routes.items()}, "routes;", len(list(img.iterdir())), "images")
    for name, why in skipped.items():
        print("  skipped", name, "->", why[:90])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
