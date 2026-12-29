from .policy import Detection


def in_field(x, y, width, height):
    """False for the game's own buttons and icons, which are round and token-like too."""
    top = y < height * 0.17
    hotbar = y > height * 0.86 and 0.36 < x / width < 0.71
    event = x > width * 0.93 and 0.38 < y / height < 0.58
    return not (top or hotbar or event)


class Detector:
    def __init__(self, weights, confidence, imgsz):
        import torch
        from ultralytics import YOLO
        self.model = YOLO(str(weights))
        self.args = dict(conf=confidence, imgsz=imgsz, verbose=False,
                         device=0 if torch.cuda.is_available() else "cpu")

    def __call__(self, frame):
        r = self.model.predict(frame, **self.args)[0]
        h, w = frame.shape[:2]
        return [Detection(r.names[int(c)], float(p), float(b[0]), float(b[1]))
                for b, p, c in zip(r.boxes.xywh.tolist(), r.boxes.conf.tolist(),
                                   r.boxes.cls.tolist())
                if in_field(b[0], b[1], w, h)]
