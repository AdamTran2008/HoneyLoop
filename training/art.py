"""Download the token pictures that compose.py needs into data/art (ignored by git)."""
import json
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from honeyloop.config import ROOT
from training.token_list import KINDS

ART = ROOT / "data" / "art"
API = "https://bee-swarm-simulator.fandom.com/api.php?"


def fetch(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}),
                                  timeout=30).read()


def path(kind, name):
    return ART / kind / (re.sub(r"[^\w+]", "_", name) + ".png")


def get(job):
    kind, name, file = job
    p = path(kind, name)
    if p.exists():
        return None
    q = urllib.parse.urlencode({"action": "query", "titles": "File:" + file, "prop": "imageinfo",
                                "iiprop": "url", "format": "json"})
    try:
        page = next(iter(json.loads(fetch(API + q))["query"]["pages"].values()))
        url = page["imageinfo"][0]["url"]
        a = cv2.imdecode(np.frombuffer(fetch(url + ("&" if "?" in url else "?") + "format=original"),
                                       np.uint8), cv2.IMREAD_UNCHANGED)
        if a.ndim != 3 or a.shape[2] != 4:
            return f"{name}: {file} has no transparent background"
        p.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(p), a)
    except Exception as e:  # one missing picture must not stop the rest
        return f"{name}: {file}: {e!r}"


def main():
    jobs = [(k, n, f) for k, tokens in KINDS.items() for n, (f, _) in tokens.items()]
    with ThreadPoolExecutor(8) as ex:
        bad = [r for r in ex.map(get, jobs) if r]
    print(f"{len(jobs) - len(bad)} of {len(jobs)} token pictures in {ART}")
    print("\n".join(bad))


if __name__ == "__main__":
    main()
