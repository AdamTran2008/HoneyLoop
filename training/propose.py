"""Speed up labelling: the current model proposes boxes, a person rejects the wrong ones.

    python -m training.propose make --model starter.pt --every 4   -> sheets of numbered crops
    python -m training.propose accept --reject 3,17,40-44          -> writes the label files

With `make --extra`, frames that have labels are searched for tokens the labels missed, and
`accept` adds the good ones.
"""
import argparse
import json

import cv2
import numpy as np

from honeyloop.config import ROOT
from training.compose import apart
from training.compose import boxes as labelled

OUT = ROOT / "data" / "review"
CELL, COLS, ROWS = 96, 18, 9


def make(model, every, conf, imgsz, sessions, extra=False):
    from ultralytics import YOLO
    net = YOLO(model)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("sheet-*.png"):
        old.unlink()
    items, cells = [], []
    for session in sorted((ROOT / "data" / "raw").iterdir()):
        if sessions and session.name not in sessions:
            continue
        todo = [p for i, p in enumerate(sorted(session.glob("*.jpg")))
                if i % every == 0 and p.with_suffix(".txt").exists() == extra]
        for path in todo:
            image = cv2.imread(str(path))
            h, w = image.shape[:2]
            boxes = net.predict(image, conf=conf, iou=0.5, imgsz=imgsz, verbose=False)[0].boxes
            entry = {"image": str(path), "boxes": [], "add": extra}
            known = labelled(path.with_suffix(".txt"), w, h) if extra else []
            for b in boxes.xyxy.tolist():
                x1, y1, x2, y2 = (int(round(v)) for v in b)
                # The top bar, menus and hotbar never contain tokens.
                if y1 < h * 0.17 or (y2 > h * 0.89 and w * 0.36 < (x1 + x2) / 2 < w * 0.71):
                    continue
                if not apart((x1, y1, x2, y2), known, gap=0.4):
                    continue
                pad = 6
                crop = image[max(0, y1 - pad):y2 + pad, max(0, x1 - pad):x2 + pad]
                k = (CELL - 4) / max(crop.shape[:2])
                crop = cv2.resize(crop, None, fx=k, fy=k)
                cell = np.full((CELL, CELL, 3), 40, np.uint8)
                cell[:crop.shape[0], :crop.shape[1]] = crop
                n = len(cells)
                cv2.putText(cell, str(n), (2, CELL - 4), 0, 0.42, (0, 0, 0), 3)
                cv2.putText(cell, str(n), (2, CELL - 4), 0, 0.42, (0, 255, 255), 1)
                cells.append(cell)
                entry["boxes"].append([n, (x1 + x2) / 2 / w, (y1 + y2) / 2 / h,
                                       (x2 - x1) / w, (y2 - y1) / h])
            items.append(entry)
    (OUT / "items.json").write_text(json.dumps(items))
    per = COLS * ROWS
    for s in range(0, len(cells), per):
        page = cells[s:s + per]
        page += [np.zeros((CELL, CELL, 3), np.uint8)] * (-len(page) % COLS)
        rows = [np.hstack(page[i:i + COLS]) for i in range(0, len(page), COLS)]
        cv2.imwrite(str(OUT / f"sheet-{s // per}.png"), np.vstack(rows))
    print(len(items), "images,", len(cells), "proposals in", OUT)


def accept(reject):
    bad = set()
    for part in filter(None, reject.split(",")):
        a, _, b = part.partition("-")
        bad |= set(range(int(a), int(b or a) + 1))
    kept = 0
    for e in json.loads((OUT / "items.json").read_text()):
        good = [b[1:] for b in e["boxes"] if b[0] not in bad]
        kept += len(good)
        with open(e["image"].rsplit(".", 1)[0] + ".txt", "a" if e.get("add") else "w") as f:
            f.writelines("0 " + " ".join(f"{v:.6f}" for v in b) + "\n" for b in good)
    print("kept", kept, "rejected", len(bad))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["make", "accept"])
    ap.add_argument("--model", default=str(ROOT / "models" / "best.pt"))
    ap.add_argument("--every", type=int, default=1)
    ap.add_argument("--conf", type=float, default=0.3)
    ap.add_argument("--imgsz", type=int, default=960)
    ap.add_argument("--sessions", nargs="*")
    ap.add_argument("--extra", action="store_true")
    ap.add_argument("--reject", default="")
    a = ap.parse_args()
    if a.action == "make":
        make(a.model, a.every, a.conf, a.imgsz, a.sessions, a.extra)
    else:
        accept(a.reject)
