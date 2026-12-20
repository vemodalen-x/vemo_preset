"""Local photographic preferences. No pixel data or file paths in stored profiles."""

import re
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import exifread
import numpy as np
import rawpy
from PIL import Image

from .images import RAW, read
from .util import check_cancel

SIDES = ("个人", "画报", "封面")
SCENES = ("明亮", "低光", "日常")
VERSION = 1


def stem(path):
    # Only strip an explicit export suffix. Numeric frame counters alone are not IDs.
    return re.sub(r"[-_](编辑|edit|edited)(-\d+)?$", "", path.stem.casefold())


def capture(path):
    try:
        if path.suffix.casefold() in RAW:
            with path.open("rb") as fp:
                tags = exifread.process_file(
                    fp, details=False, extract_thumbnail=False, stop_tag="DateTimeOriginal"
                )
                model, stamp = tags.get("Image Model"), tags.get("EXIF DateTimeOriginal")
        else:
            with Image.open(path) as im:
                tags = im.getexif()
                model, stamp = tags.get(272), tags.get_ifd(34665).get(36867)
        if model and stamp and re.fullmatch(r"\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}", str(stamp)):
            return stem(path), str(model).strip().casefold(), str(stamp)
    except (OSError, ValueError, KeyError, IndexError, TypeError, OverflowError):
        pass
    return None


def match_pairs(outputs, originals, progress=lambda *a: None, cancel=None):
    """Require an unambiguous stem, camera and capture time. Never write to either tree."""
    raw_index = defaultdict(list)
    for p in Path(originals).rglob("*"):
        check_cancel(cancel)
        if p.suffix.lower() in RAW and not p.is_symlink() and p.is_file():
            raw_index[stem(p)].append(p)
    exported = sorted(
        p
        for p in Path(outputs).rglob("*")
        if p.suffix.lower() in (".jpg", ".jpeg") and not p.is_symlink() and p.is_file()
    )
    matches, cache, stats = {}, {}, Counter()
    for i, jpg in enumerate(exported):
        check_cancel(cancel)
        if i % 20 == 0:
            progress(i, len(exported), "核对相机和拍摄时间")
        paths = raw_index.get(stem(jpg), [])
        if not paths:
            stats["no_stem"] += 1
            continue
        ref = capture(jpg)
        if not ref:
            stats["no_exif"] += 1
            continue
        if ref in matches:
            stats["repeat"] += 1
            continue
        found = []
        for raw in paths:
            check_cancel(cancel)
            if raw not in cache:
                cache[raw] = capture(raw)
            if cache[raw] == ref:
                found.append(raw)
        if len(found) == 1:
            matches[ref] = (found[0], jpg)
        else:
            stats["ambiguous" if found else "mismatch"] += 1
    stats.update(scanned=len(exported), matched=len(matches))
    return list(matches.values()), dict(stats)


def detector():
    path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_alt2.xml"
    if not path.is_file():
        raise ValueError("缺少 OpenCV 人像检测文件，请检查安装。")
    # Read in memory so Windows installations under non-ASCII paths work too.
    storage = cv2.FileStorage(
        path.read_text(encoding="utf-8"), cv2.FILE_STORAGE_READ | cv2.FILE_STORAGE_MEMORY
    )
    try:
        model = cv2.CascadeClassifier()
        model.read(storage.getFirstTopLevelNode())
    finally:
        storage.release()
    if model.empty():
        raise ValueError("人像检测器加载失败")
    return model


def observations(im, model=None):
    """Light and color only, no identity features."""
    rgb = np.asarray(im.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    p = np.percentile(gray, [10, 50, 90])
    a, b = np.median(lab[::3, ::3, 1:].reshape(-1, 2), axis=0) - 128
    sat = np.median(np.ptp(rgb[::3, ::3], axis=2))
    face = None
    if model is not None:
        boxes = model.detectMultiScale(
            cv2.equalizeHist(gray), scaleFactor=1.12, minNeighbors=6, minSize=(32, 32)
        )
        if len(boxes):
            x, y, w, h = map(int, max(boxes, key=lambda f: f[2] * f[3]))
            roi = lab[y + h // 4 : y + 4 * h // 5, x + w // 5 : x + 4 * w // 5]
            face = np.median(roi.reshape(-1, 3), axis=0).tolist()
    return [round(float(v), 2) for v in [*p, a, b, sat]], face


def scene(x):
    if x[1] >= 145 and x[2] >= 200:
        return SCENES[0]
    return SCENES[1] if x[1] < 86 else SCENES[2]


def observe_pair(raw, jpg, model):
    final = read(jpg, 384)
    y, end = observations(final, model)
    if end is None:
        return None
    original = read(raw, 384)
    if (original.width > original.height) != (final.width > final.height):
        return None
    x, start = observations(original, model)
    if start is None:
        return None
    delta = np.subtract([*y, *end], [*x, *start])
    if abs(delta[1]) > 96 or abs(delta[6]) > 85:
        return None
    return dict(x=x, delta=delta.round(2).tolist())


def learn(pairs, progress=lambda *a: None, cancel=None):
    samples = []
    errors = 0
    model = detector()
    for i, (raw, jpg) in enumerate(pairs):
        check_cancel(cancel)
        if i % 5 == 0:
            progress(i, len(pairs), f"分析光线与肤色 · {len(samples)} 对可用")
        try:
            item = observe_pair(raw, jpg, model)
        except (OSError, ValueError, RuntimeError, cv2.error, rawpy.LibRawError):
            errors += 1
            continue
        if item:
            samples.append(item)
    check_cancel(cancel)
    if len(samples) < 5:
        raise ValueError("至少需要 5 对能匹配并检测到人脸的同向照片，请检查 EXIF 和目录。")
    return dict(version=VERSION, samples=samples, matched=len(pairs), unreadable=errors)


def predict(profile, x):
    """Robust nearest-light transfer. Values are proxy changes, not recovered slider settings."""
    if profile.get("version") != VERSION or len(profile.get("samples", [])) < 5:
        raise ValueError("个人样本不足或版本不支持")
    samples = profile["samples"]
    inputs = np.asarray([item["x"] for item in samples], dtype=float)
    deltas = np.asarray([item["delta"] for item in samples], dtype=float)
    if (
        inputs.shape != (len(samples), 6)
        or deltas.shape != (len(samples), 9)
        or not np.isfinite(inputs).all()
        or not np.isfinite(deltas).all()
    ):
        raise ValueError("个人样本格式不正确")
    distance = np.linalg.norm((inputs - x) / [36, 43, 36, 15, 15, 24], axis=1)
    count = min(21, max(5, int(np.sqrt(len(samples)))))
    indices = np.argsort(distance, kind="stable")[:count]
    weight = min(1.0, 2 / max(1, float(np.median(distance[indices]))))
    bounds = np.array([25, 42, 26, 9, 9, 18, 30, 8, 8])
    shift = np.clip(np.median(deltas[indices], axis=0), -bounds, bounds) * weight
    return dict(
        scene=scene(x), neighbors=count, delta=shift.round(2).tolist(), support=round(weight, 2)
    )


def face_regions(im, model):
    gray = cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY)
    boxes = model.detectMultiScale(
        cv2.equalizeHist(gray), scaleFactor=1.12, minNeighbors=6, minSize=(32, 32)
    )
    return [
        [
            (int(x) + w * 0.5) / im.width,
            (int(y) + h * 0.54) / im.height,
            float(w) / im.width,
            float(h) / im.height,
        ]
        for x, y, w, h in boxes
    ]


def predict_photo(profile, path, model, regions=None):
    im = read(path, 384)
    result = predict(profile, observations(im)[0])
    result["regions"] = face_regions(im, model) if regions is None else regions
    return result


def recipe(prediction, style=SIDES[0], amount=75):
    """Map local observations to bounded develop sliders, excluding camera-specific Kelvin."""
    if style not in SIDES:
        raise ValueError("未知方向")
    low, mid, high, a, b, sat, face, red, yellow = prediction["delta"]
    # The base renderer normalizes brightness by default. Personal recipes bypass that.
    bias = {SIDES[0]: (0, 0, 0, 9), SIDES[1]: (10, -5, -5, 18), SIDES[2]: (6, 8, 4, 5)}[style]
    contrast, ev, color, grain = bias
    params = dict(
        Exposure2012=round((mid + ev) / 113, 3),
        Shadows2012=round((low - mid * 0.55) * 1.2),
        Highlights2012=round(high - mid * 0.6),
        Contrast2012=contrast,
        Saturation=round(sat * 0.4 + color),
        GrainAmount=grain,
        PostCropVignetteAmount=-4 if style != SIDES[0] else 0,
    )
    return dict(
        name="自然人像",
        amount=amount,
        protect=True,
        params=params,
        learned=dict(
            style=style,
            scene=prediction["scene"],
            tint=[a, b],
            skin=[red, yellow],
            lift=max(-10, min(14, face - mid * 0.6)),
            regions=prediction.get("regions", []),
        ),
    )


def recommended(votes, light):
    """A preference is evidence only after actual choices. Ties keep the personal baseline."""
    counts = Counter(v["style"] for v in votes if v.get("scene") == light and v.get("style") in SIDES)
    top = counts.most_common(2)
    if not top or (len(top) == 2 and top[0][1] == top[1][1]):
        return SIDES[0]
    return top[0][0]
