"""Tree masks, descriptors and similarity for the report's four feature groups."""
from dataclasses import dataclass
import hashlib
import math

import cv2 as cv
import numpy as np

SIZE = 256
SIFT_LIMIT = 120
WEIGHTS = dict(shape=0.40, texture=0.20, color=0.30, local=0.10)
VERSION = 1
cv.setNumThreads(1)


@dataclass
class Feature:
    shape: np.ndarray
    lbp: np.ndarray
    glcm: np.ndarray
    rgb: np.ndarray
    hsv: np.ndarray
    green: float
    saturation: float
    brightness: float
    sift: np.ndarray

    def values(self):
        return {
            "aspect": float(self.shape[0]), "crown": float(self.shape[1]),
            "circularity": float(self.shape[2]), "rgb": self.rgb.tolist(),
            "green": self.green, "saturation": self.saturation,
            "brightness": self.brightness, "glcm": self.glcm.tolist(),
            "lbp_top_bins": largest_bins(self.lbp),
            "hsv_top_bins": largest_bins(self.hsv),
            "sift_count": len(self.sift),
        }


def largest_bins(histogram):
    indices = np.argsort(-histogram, kind="stable")[:5]
    return [[int(i), float(histogram[i])] for i in indices if histogram[i] > 0]


def encode_png(pixels):
    ok, encoded = cv.imencode(".png", pixels)
    if not ok:
        raise ValueError("Không thể mã hóa ảnh PNG.")
    return encoded.tobytes()


def prepare(raw):
    decoded = cv.imdecode(np.frombuffer(raw, np.uint8), cv.IMREAD_UNCHANGED)
    if decoded is None or decoded.size == 0 or decoded.dtype != np.uint8:
        raise ValueError("Cần ảnh PNG hoặc JPEG 8 bit đọc được.")
    if decoded.ndim == 2:
        decoded = cv.cvtColor(decoded, cv.COLOR_GRAY2BGR)
    h, w = decoded.shape[:2]
    scale = SIZE / max(h, w)
    width, height = max(1, round(w * scale)), max(1, round(h * scale))
    resized = cv.resize(decoded, (width, height), interpolation=cv.INTER_AREA if scale < 1 else cv.INTER_LINEAR)
    bgr = np.ascontiguousarray(resized[:, :, :3])
    if resized.shape[2] == 4 and np.any(resized[:, :, 3] < 128):
        mask = resized[:, :, 3] >= 128
    else:
        if min(width, height) < 16:
            raise ValueError("Ảnh quá hẹp để tách nền.")
        labels = np.zeros((height, width), dtype=np.uint8)
        bg = np.zeros((1, 65), dtype=np.float64)
        fg = np.zeros((1, 65), dtype=np.float64)
        margin = max(1, round(min(width, height) * 0.035))
        cv.grabCut(bgr, labels, (margin, margin, width - 2 * margin, height - 2 * margin),
                   bg, fg, 3, cv.GC_INIT_WITH_RECT)
        mask = (labels == cv.GC_FGD) | (labels == cv.GC_PR_FGD)
    if np.count_nonzero(mask) < 64:
        raise ValueError("Không tìm được vùng cây đủ lớn. Hãy dùng ảnh PNG đã tách nền.")
    canvas = np.zeros((SIZE, SIZE, 4), dtype=np.uint8)
    x, y = (SIZE - width) // 2, (SIZE - height) // 2
    view = canvas[y:y + height, x:x + width]
    view[:, :, :3] = np.where(mask[:, :, None], bgr, 0)
    view[:, :, 3] = mask.astype(np.uint8) * 255
    return canvas


def fingerprint(canvas):
    return hashlib.sha256(canvas.tobytes()).hexdigest()


def shape_features(mask):
    ys, xs = np.nonzero(mask)
    height = int(np.ptp(ys)) + 1
    width = int(np.ptp(xs)) + 1
    crown = xs[ys < int(ys.min()) + math.ceil(0.60 * height)]
    edges, _ = cv.findContours(mask, cv.RETR_LIST, cv.CHAIN_APPROX_SIMPLE)
    perimeter = sum(cv.arcLength(edge, True) for edge in edges)
    area = len(xs)
    circularity = min(1.0, 4 * math.pi * area / perimeter ** 2) if perimeter else 0.0
    return np.array([width / height, (int(np.ptp(crown)) + 1) / height, circularity])


def offsets(array, dx, dy):
    h, w = array.shape
    return (array[max(0, -dy):h - max(0, dy), max(0, -dx):w - max(0, dx)],
            array[max(0, dy):h - max(0, -dy), max(0, dx):w - max(0, -dx)])


def texture_features(gray, valid):
    neighbors = [(-1,-1), (0,-1), (1,-1), (1,0), (1,1), (0,1), (-1,1), (-1,0)]
    padded = np.pad(gray, 1)
    h, w = gray.shape
    centers = cv.erode(valid.astype(np.uint8), np.ones((3, 3), np.uint8),
                       borderType=cv.BORDER_CONSTANT, borderValue=0).astype(bool)
    codes = np.zeros((h, w), np.uint8)
    for bit, (dx, dy) in enumerate(neighbors):
        codes |= ((padded[1 + dy:1 + dy + h, 1 + dx:1 + dx + w] >= gray).astype(np.uint8) << bit)
    lbp = np.bincount(codes[centers], minlength=256).astype(np.float32)
    if lbp.sum():
        lbp /= lbp.sum()

    quantized = gray // 16
    levels = np.arange(16, dtype=np.float64)
    difference = (levels[:, None] - levels) ** 2
    statistics = []
    for dx, dy in ((1,0), (1,1), (0,1), (-1,1)):
        a, b = offsets(quantized, dx, dy)
        ma, mb = offsets(valid, dx, dy)
        pair = ma & mb
        counts = np.bincount(a[pair].astype(np.int32) * 16 + b[pair], minlength=256)
        matrix = counts.reshape(16, 16)
        matrix = matrix + matrix.T
        if matrix.sum() == 0:
            continue
        p = matrix / matrix.sum()
        marginal = p.sum(axis=0)
        mean = levels @ marginal
        centered = levels - mean
        variance = centered ** 2 @ marginal
        corr = centered @ p @ centered / variance if variance > 1e-10 else 1.0
        statistics.append([float((p * difference).sum()),
                           float((p / (1 + difference)).sum()),
                           float(np.sqrt((p ** 2).sum())), float(np.clip(corr, -1, 1))])
    return lbp, np.mean(statistics, axis=0) if statistics else np.zeros(4)


def extract(canvas):
    mask = canvas[:, :, 3]
    valid = mask > 0
    bgr = np.ascontiguousarray(canvas[:, :, :3])
    gray = cv.cvtColor(bgr, cv.COLOR_BGR2GRAY)
    lbp, glcm = texture_features(gray, valid)
    hsv_pixels = cv.cvtColor(bgr, cv.COLOR_BGR2HSV)[valid]
    hue, sat, value = hsv_pixels.T.astype(np.int32)
    codes = (hue * 16 // 180) * 32 + (sat // 32) * 4 + value // 64
    hsv = np.bincount(codes, minlength=512).astype(np.float32) / len(codes)
    green = float(np.mean((hue >= 35) & (hue <= 85) & (sat >= 50) & (value >= 35)))
    inner = cv.erode(mask, np.ones((3,3), np.uint8), borderType=cv.BORDER_CONSTANT, borderValue=0)
    points = cv.SIFT_create(nfeatures=SIFT_LIMIT)
    _, sift = points.detectAndCompute(gray, inner)
    descriptors = np.empty((0, 128), np.float32) if sift is None else sift[:SIFT_LIMIT]
    return Feature(shape_features(mask), lbp, glcm, bgr[valid].mean(axis=0)[::-1],
                   hsv, green, float(sat.mean() / 255), float(value.mean() / 255), descriptors)


def intersection(a, b):
    return float(np.clip(np.minimum(a, b).sum(), 0, 1))


def local_score(a, b):
    if min(len(a), len(b)) < 2:
        return 0.0
    matcher = cv.BFMatcher(cv.NORM_L2)
    def accepted(source, target):
        return {(m.queryIdx, m.trainIdx) for m, n in matcher.knnMatch(source, target, k=2)
                if m.distance < 0.75 * n.distance}
    forward = accepted(a, b)
    backward = {(y, x) for x, y in accepted(b, a)}
    return len(forward & backward) / min(len(a), len(b))


def scores(a, b):
    shape_delta = np.abs(np.log(a.shape[:2] / b.shape[:2]))
    shape = math.exp(-float(shape_delta.sum()) - abs(a.shape[2] - b.shape[2]))
    texture_delta = np.abs(a.glcm - b.glcm) / np.array([225, 1, 1, 2])
    texture = 0.60 * intersection(a.lbp, b.lbp) + 0.40 * (1 - float(texture_delta.mean()))
    avg_rgb = float(np.abs(a.rgb - b.rgb).mean() / 255)
    color_delta = (avg_rgb + abs(a.green - b.green) + abs(a.saturation - b.saturation)
                   + abs(a.brightness - b.brightness)) / 4
    color = 0.70 * intersection(a.hsv, b.hsv) + 0.30 * (1 - color_delta)
    parts = dict(shape=shape, texture=texture, color=color, local=local_score(a.sift, b.sift))
    return parts | {"score": sum(WEIGHTS[k] * v for k, v in parts.items())}
