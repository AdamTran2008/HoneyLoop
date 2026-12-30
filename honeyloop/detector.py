import numpy as np

from .policy import Detection


def in_field(x, y, width, height):
    """False for the game's own buttons and icons, which are round and token-like too."""
    top = y < height * 0.17
    hotbar = y > height * 0.86 and 0.36 < x / width < 0.71
    event = x > width * 0.93 and 0.38 < y / height < 0.58
    return not (top or hotbar or event)


class Detector:
    def __init__(self, weights, confidence, imgsz, sorter=None):
        import torch
        from ultralytics import YOLO
        self.model, self.sorter = YOLO(str(weights)), sorter
        self.args = dict(conf=confidence, imgsz=imgsz, verbose=False,
                         device=0 if torch.cuda.is_available() else "cpu")
        self(np.zeros((1009, 1920, 3), np.uint8))  # the first picture takes seconds

    def __call__(self, frame):
        r = self.model.predict(frame, **self.args)[0]
        h, w = frame.shape[:2]
        found = [(b, p, r.names[int(c)]) for b, p, c in zip(
            r.boxes.xyxy.tolist(), r.boxes.conf.tolist(), r.boxes.cls.tolist())
            if in_field((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, w, h)]
        names = self.sorter(frame, [b for b, *_ in found]) if self.sorter else [n for *_, n in found]
        return [Detection(n, p, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for (b, p, _), n in zip(found, names)]
