"""Step 3: train the token detector on your labelled screenshots."""
import argparse
import json
import shutil
from pathlib import Path

from honeyloop.config import ROOT, load


# Always scored on these, never trained on, so every round is measured on the same recordings.
HELD_OUT = ("run3", "sunflower-1")


def split(raw):
    """Hold out whole sessions. Neighbouring frames look almost identical, so a random
    split would leak training images into validation and report a falsely high score."""
    sessions = {}
    for img in sorted(Path(raw).glob("*/*.jpg")):
        if img.with_suffix(".txt").exists():
            sessions.setdefault(img.parent.name, []).append(img)
    if not sessions:
        raise SystemExit("No labelled images. Run collect, then label.")
    names = sorted(sessions)
    if set(HELD_OUT) < set(names):
        return ([p for n in names if n not in HELD_OUT for p in sessions[n]],
                [p for n in HELD_OUT for p in sessions[n]])
    if len(names) > 1:
        k = max(1, round(len(names) * 0.2))
        return ([p for n in names[:-k] for p in sessions[n]],
                [p for n in names[-k:] for p in sessions[n]])
    print("WARNING: only one session, so the validation score will be optimistic.")
    only = sessions[names[0]]
    if len(only) < 5:
        raise SystemExit("Label at least 5 images first.")
    cut = int(len(only) * 0.8)
    return only[:cut], only[cut:]


def train(raw, classes, out, epochs, imgsz=640, batch=4, runs=ROOT / "runs", drawn=None,
          start="yolo11n.pt", workers=2):
    import torch
    from ultralytics import YOLO, settings
    settings.update({"sync": False})  # no usage analytics
    tr, va = split(raw)
    extra = sorted(Path(drawn).glob("*.jpg")) if drawn else []
    # Real frames count three times when mixed with drawn ones; validation stays real only.
    tr = tr * 3 + extra if extra else tr
    for img in tr + va:  # the trainer would silently drop these
        ids = {int(line.split()[0]) for line in img.with_suffix(".txt").read_text().splitlines()}
        if ids and max(ids) >= len(classes):
            raise SystemExit(f"{img.with_suffix('.txt')} uses class {max(ids)}, "
                             f"but config.toml only has {len(classes)}")
    runs = Path(runs)
    runs.mkdir(parents=True, exist_ok=True)
    for name, items in (("train", tr), ("val", va)):
        (runs / f"{name}.txt").write_text("\n".join(p.resolve().as_posix() for p in items))
    # JSON is valid YAML, which saves a dependency.
    data = runs / "data.yaml"
    data.write_text(json.dumps({"path": runs.resolve().as_posix(), "train": "train.txt",
                                "val": "val.txt", "names": dict(enumerate(classes))}))
    print(f"{len(tr)} training ({len(extra)} drawn) / {len(va)} validation images")
    model = YOLO(str(start))  # yolo11n is pretrained on COCO = transfer learning
    # Token colour and icon carry the meaning, so barely shift hue and keep the shapes round.
    model.train(data=str(data), epochs=epochs, imgsz=imgsz, batch=batch, workers=workers,
                device=0 if torch.cuda.is_available() else "cpu", project=str(runs.resolve()),
                name="tokens", hsv_h=0.005, fliplr=0.5, patience=25,
                plots=False, verbose=False)
    best = Path(model.trainer.best)
    m = YOLO(str(best)).val(data=str(data), imgsz=imgsz, workers=0, verbose=False,
                            project=str(runs.resolve()), name="val")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(best, out)
    result = {"precision": m.box.mp, "recall": m.box.mr, "mAP50": m.box.map50,
              "mAP50-95": m.box.map}
    print({k: round(float(v), 3) for k, v in result.items()}, "->", out)
    return result


def main():
    cfg = load()
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=100)
    ap.add_argument("--batch", type=int, default=4, help="lower this if the GPU runs out of memory")
    ap.add_argument("--drawn", action="store_true", help="add the frames from training.compose")
    ap.add_argument("--start", default="yolo11n.pt", help="continue from this model")
    ap.add_argument("--out", default=str(ROOT / cfg["detect"]["model"]))
    a = ap.parse_args()
    train(ROOT / "data" / "raw", cfg["classes"], a.out, a.epochs, cfg["detect"]["imgsz"], a.batch,
          drawn=ROOT / "data" / "drawn" if a.drawn else None, start=a.start)


if __name__ == "__main__":
    main()
