"""The second AI: the detector finds coins, this one sorts them, so rare drops come first."""
import cv2
import numpy as np

GROUPS = ("rare", "link", "boost", "ability", "common", "nothing")
SIZE = 96


def cut(image, box, pad=.12):
    """The coin with a little around it, as a SIZE x SIZE picture."""
    x1, y1, x2, y2 = box
    half = max(x2 - x1, y2 - y1) * (.5 + pad)
    x, y, (h, w) = (x1 + x2) / 2, (y1 + y2) / 2, image.shape[:2]
    a, b, c, d = (int(round(v)) for v in (x - half, y - half, x + half, y + half))
    part = image[max(0, b):min(h, d), max(0, a):min(w, c)]
    if part.size == 0:
        return np.zeros((SIZE, SIZE, 3), np.uint8)
    edge = (max(0, -b), max(0, d - h), max(0, -a), max(0, c - w))
    if any(edge):  # at the edge of the screen
        part = cv2.copyMakeBorder(part, *edge, cv2.BORDER_REPLICATE)
    return cv2.resize(part, (SIZE, SIZE), interpolation=cv2.INTER_AREA)


def network(pretrained=False):
    """A small network that already knows shapes and colours from ordinary photos."""
    from torch import nn
    from torchvision.models import MobileNet_V3_Small_Weights, mobilenet_v3_small
    net = mobilenet_v3_small(weights=MobileNet_V3_Small_Weights.DEFAULT if pretrained else None)
    net.classifier[3] = nn.Linear(net.classifier[3].in_features, len(GROUPS))
    return net


def tensor(pictures):
    import torch
    x = torch.from_numpy(np.stack(pictures)[..., ::-1].copy()).permute(0, 3, 1, 2).float() / 255
    mean, std = torch.tensor([.485, .456, .406]), torch.tensor([.229, .224, .225])
    return (x - mean[:, None, None]) / std[:, None, None]


class Sorter:
    BATCH = 16

    def __init__(self, weights, sure=.7):
        import torch
        self.device, self.sure = "cuda" if torch.cuda.is_available() else "cpu", sure
        self.net = network()
        self.net.load_state_dict({k: v.float() if v.is_floating_point() else v for k, v in torch.load(
            weights, map_location="cpu", weights_only=True).items()})
        self.net.eval().to(self.device)
        self.scores([np.zeros((SIZE, SIZE, 3), np.uint8)])  # get the slow first time over with

    def scores(self, coins):
        """Always in batches of the same size: the graphics card needs 4 seconds to prepare for
        each new size, and that long we would walk on blindly."""
        import torch
        out = []
        with torch.inference_mode():
            for i in range(0, len(coins), self.BATCH):
                part = coins[i:i + self.BATCH]
                full = part + [np.zeros_like(part[0])] * (self.BATCH - len(part))
                out.append(self.net(tensor(full).to(self.device)).softmax(1).cpu()[:len(part)])
        return torch.cat(out)

    def __call__(self, image, boxes):
        """The group of every box, or "token" when it isn't sure."""
        if not len(boxes):
            return []
        p = self.scores([cut(image, b) for b in boxes])
        best, which = p.max(1)
        # A wrong "rare" means a long walk for nothing, and a wrong "nothing" a lost drop.
        need = [min(.99, self.sure + {"rare": .1, "nothing": .2}.get(g, 0)) for g in GROUPS]
        return [GROUPS[i] if s >= need[i] else "token" for s, i in zip(best.tolist(), which.tolist())]
