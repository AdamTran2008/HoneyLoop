"""Fake screenshots with correct labels, to test the training pipeline end to end.
Discs are tokens; squares are decoys without a label, like the bees in the real game.
A model trained on these does NOT work in the real game."""
import cv2
import numpy as np

STYLE = [((0, 200, 255), "circle"), ((80, 255, 80), "circle"),
         ((240, 240, 240), "square"), ((160, 60, 160), "square")]


def generate(root, sessions=3, frames=60, seed=0, size=(640, 384)):
    rng, (w, h) = np.random.default_rng(seed), size
    for s in range(sessions):
        folder = root / f"synth-{s}"
        folder.mkdir(parents=True, exist_ok=True)
        for n in range(frames):
            base = np.array([40, 130, 50]) + rng.integers(-25, 25, 3)
            noise = rng.normal(0, 18, (h // 8, w // 8, 3))
            img = cv2.resize((base + noise).clip(0, 255).astype(np.uint8), (w, h))
            lines = []
            for _ in range(rng.integers(0, 8)):
                c, r = int(rng.integers(len(STYLE))), int(rng.integers(10, 24))
                x, y = int(rng.integers(r, w - r)), int(rng.integers(r, h - r))
                color, shape = STYLE[c]
                if shape == "circle":
                    cv2.circle(img, (x, y), r, color, -1)
                    cv2.circle(img, (x, y), r // 2, (30, 30, 30), 2)
                else:
                    cv2.rectangle(img, (x - r, y - r), (x + r, y + r), color, -1)
                if shape == "circle":
                    lines.append(f"0 {x / w:.6f} {y / h:.6f} {2 * r / w:.6f} {2 * r / h:.6f}\n")
            cv2.imwrite(str(folder / f"{n:05d}.jpg"), img)
            (folder / f"{n:05d}.txt").write_text("".join(lines))
