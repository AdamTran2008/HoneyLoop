"""Step 1: save screenshots while YOU play. Each run is its own session folder."""
import argparse
import time

import cv2

from honeyloop import keys, window
from honeyloop.config import ROOT


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--every", type=float, default=1.5, help="seconds between shots")
    a = ap.parse_args()
    out = ROOT / "data" / "raw" / time.strftime("%Y%m%d-%H%M%S")
    out.mkdir(parents=True)
    grabber, n = window.Grabber(), 0
    print(f"Saving to {out}\nOnly records while Roblox is focused. F3 stops.")
    due = 0.0
    while not keys.pressed(keys.F3):
        hwnd = window.find() if time.time() >= due else None
        if hwnd and window.focused(hwnd):
            frame = grabber.grab(hwnd)
            if frame is not None:
                cv2.imwrite(str(out / f"{n:05d}.jpg"), frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
                n += 1
                print(f"\r{n} frames", end="", flush=True)
            due = time.time() + a.every
        time.sleep(0.03)
    print(f"\nDone: {n} frames")


if __name__ == "__main__":
    main()
