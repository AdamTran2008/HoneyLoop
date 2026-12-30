"""Command line version. --watch shows what the AI sees and presses nothing."""
import argparse
import threading
import time

import cv2

from . import keys, window
from .config import ROOT, load
from .policy import Gatherer


def load_detector(cfg):
    """None if there is no model: the bot then walks a square instead."""
    d = cfg["detect"]
    weights = ROOT / d["model"]
    if not weights.exists():
        return None
    from .detector import Detector
    sorter = None
    if (ROOT / d["kinds"]).exists():
        from .kinds import Sorter
        sorter = Sorter(ROOT / d["kinds"])
    return Detector(weights, d["confidence"], d["imgsz"], sorter)


def watch(cfg):
    detector = load_detector(cfg)
    if detector is None:
        raise SystemExit("models/best.pt is missing.")
    hwnd, grabber = window.find(), window.Grabber()
    if not hwnd:
        raise SystemExit("Roblox isn't open.")
    g, last = Gatherer(cfg["gather"], cfg["priority"]), time.perf_counter()
    while not keys.pressed(keys.F3):
        frame = grabber.grab(hwnd)
        if frame is None:
            break
        found = detector(frame)
        held = g.step(found, frame.shape[1], frame.shape[0])
        now = time.perf_counter()
        for d in found:
            color = (0, 255, 0) if d == g.target else (0, 200, 255)
            cv2.circle(frame, (int(d.x), int(d.y)), 18, color, 3)
            cv2.putText(frame, f"{d.name} {d.conf:.2f}", (int(d.x) + 20, int(d.y)), 0, 0.5, color, 2)
        cv2.putText(frame, f"{'+'.join(held)}  {1 / max(now - last, 1e-6):.0f} fps", (10, 30), 0,
                    0.9, (255, 255, 255), 2)
        last = now
        cv2.imshow("HoneyLoop watch (F3 closes)", cv2.resize(frame, None, fx=0.5, fy=0.5))
        cv2.waitKey(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--watch", action="store_true")
    cfg = load()
    if ap.parse_args().watch:
        return watch(cfg)
    from .engine import Engine
    from .game import Game, Stop
    print("Click into Roblox and press F1. F2 pauses, F3 stops.")
    while not keys.pressed(keys.F1):
        time.sleep(0.03)
    try:
        game = Game(cfg["account"]["move_speed"])
        engine = Engine(game, cfg, load_detector(cfg), status=lambda *s: print("::", *s))
        threading.Thread(target=hotkeys, args=(game,), daemon=True).start()
        engine.run()
    except Stop as e:
        print(e)


def hotkeys(game):
    was = False
    while not game.stopped.is_set():
        now = keys.pressed(keys.F2)
        if now and not was:
            (game.paused.clear if game.paused.is_set() else game.paused.set)()
        was = now
        if keys.pressed(keys.F3):
            game.stopped.set()
        time.sleep(0.02)


if __name__ == "__main__":
    main()
