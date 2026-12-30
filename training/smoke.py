"""python -m training.smoke : proves train -> load -> detect works on fake images."""
import tempfile
from pathlib import Path

import cv2

from honeyloop.config import load
from honeyloop.detector import Detector
from training.synth import generate
from training.train import train

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        t = Path(t)
        generate(t / "raw")
        r = train(t / "raw", load()["classes"], t / "m.pt", epochs=15, imgsz=640, runs=t / "runs",
                  workers=0)  # helpers take 2 GB of memory each, and the game may be open
        generate(t / "fresh", sessions=1, frames=20, seed=99)
        det, found, real = Detector(t / "m.pt", 0.45, 640), 0, 0
        for p in (t / "fresh").glob("*/*.jpg"):
            found += len(det(cv2.imread(str(p))))
            real += len(p.with_suffix(".txt").read_text().splitlines())
        print(f"fresh images: {found} detections, {real} real objects")
        assert r["mAP50"] > 0.8 and 0.8 * real < found < 1.2 * real
        print("SMOKE OK")
