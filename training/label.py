"""Step 2: draw boxes. Drag = box, 1-9 = class, Z = undo, Space = save+next,
B = back, Q = quit. Once a model exists, it pre-draws boxes for you to correct."""
import cv2

from honeyloop.config import ROOT, load

COLORS = [(0, 220, 255), (80, 255, 80), (255, 120, 40), (255, 80, 255), (60, 60, 255)]


def read(path, w, h):
    boxes = []
    for line in path.read_text().splitlines():
        c, x, y, bw, bh = map(float, line.split())
        boxes.append((int(c), (x - bw / 2) * w, (y - bh / 2) * h,
                      (x + bw / 2) * w, (y + bh / 2) * h))
    return boxes


def write(path, boxes, w, h):
    path.write_text("".join(
        f"{c} {(x1 + x2) / 2 / w:.6f} {(y1 + y2) / 2 / h:.6f} "
        f"{(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}\n" for c, x1, y1, x2, y2 in boxes))


def main():
    cfg = load()
    names = cfg["classes"]
    images = sorted((ROOT / "data" / "raw").glob("*/*.jpg"))
    if not images:
        raise SystemExit("No screenshots yet. Run: python -m training.collect")
    model, weights = None, ROOT / cfg["detect"]["model"]
    if weights.exists():
        from ultralytics import YOLO
        model = YOLO(str(weights))
    s = {"cls": 0, "start": None, "cur": None, "boxes": [], "w": 0, "h": 0}

    def mouse(event, x, y, *_):
        x, y = min(max(x, 0), s["w"] - 1), min(max(y, 0), s["h"] - 1)
        s["cur"] = (x, y)
        if event == cv2.EVENT_LBUTTONDOWN:
            s["start"] = (x, y)
        elif event == cv2.EVENT_LBUTTONUP and s["start"]:
            (x0, y0), s["start"] = s["start"], None
            if abs(x - x0) > 4 and abs(y - y0) > 4:
                s["boxes"].append((s["cls"], min(x, x0), min(y, y0), max(x, x0), max(y, y0)))

    cv2.namedWindow("label")
    cv2.setMouseCallback("label", mouse)
    i = next((k for k, p in enumerate(images) if not p.with_suffix(".txt").exists()), 0)
    while 0 <= i < len(images):
        path, img = images[i], cv2.imread(str(images[i]))
        scale = min(1.0, 1500 / img.shape[1], 850 / img.shape[0])
        view = cv2.resize(img, None, fx=scale, fy=scale)
        s["h"], s["w"] = view.shape[:2]
        txt = path.with_suffix(".txt")
        if txt.exists():
            s["boxes"] = read(txt, s["w"], s["h"])
        elif model:
            r = model.predict(img, conf=0.35, verbose=False)[0].boxes
            s["boxes"] = [(int(c), *[v * scale for v in b])
                          for c, b in zip(r.cls.tolist(), r.xyxy.tolist())]
        else:
            s["boxes"] = []
        while True:
            show = view.copy()
            for c, *b in s["boxes"]:
                x1, y1, x2, y2 = map(int, b)
                cv2.rectangle(show, (x1, y1), (x2, y2), COLORS[c % 5], 2)
                cv2.putText(show, names[c], (x1, y1 - 4), 0, 0.5, COLORS[c % 5], 1)
            if s["start"]:
                cv2.rectangle(show, s["start"], s["cur"], COLORS[s["cls"] % 5], 1)
            cv2.putText(show, f"{i + 1}/{len(images)}  drawing: {names[s['cls']]}",
                        (10, 24), 0, 0.7, (255, 255, 255), 2)
            cv2.imshow("label", show)
            k = cv2.waitKey(15) & 0xFF
            if ord("1") <= k < ord("1") + min(9, len(names)):
                s["cls"] = k - ord("1")
            elif k == ord("z") and s["boxes"]:
                s["boxes"].pop()
            elif k == ord(" "):
                write(txt, s["boxes"], s["w"], s["h"])
                i += 1
                break
            elif k == ord("b"):
                i = max(0, i - 1)
                break
            elif k == ord("q"):
                return


if __name__ == "__main__":
    main()
