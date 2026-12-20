"""A private, file-backed index for browsing local exports. Categories are visual cues only."""

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from .taste import detector, scene
from .util import check_cancel


def describe(path, model):
    with Image.open(path) as im:
        im.draft("RGB", (256, 256))
        preview = ImageOps.exif_transpose(im)
        preview.thumbnail((320, 320))
        rgb = np.asarray(preview.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    luma = np.percentile(gray, [10, 50, 90]).astype(int).tolist()
    boxes = model.detectMultiScale(
        cv2.equalizeHist(gray), scaleFactor=1.16, minNeighbors=6, minSize=(28, 28)
    )
    temp = float((rgb[:, :, 0].astype(float) - rgb[:, :, 2]).mean())
    return dict(
        light=scene(luma),
        luma=luma,
        portrait=bool(len(boxes)),
        frame="竖幅"
        if preview.height > preview.width
        else "横幅"
        if preview.width > preview.height
        else "方形",
        hue="偏暖" if temp > 10 else "偏冷" if temp < -10 else "相近",
    )


def build_index(root, paths=None, progress=lambda *a: None, cancel=None):
    root = Path(root).resolve(strict=True)
    if paths is None:
        paths = sorted(p for p in root.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg"))
    rows = []
    failures = 0
    model = detector()
    for i, p in enumerate(paths):
        check_cancel(cancel)
        if i % 20 == 0:
            progress(i, len(paths), "索引手修样片")
        p = Path(p)
        if p.is_symlink() or not p.resolve().is_relative_to(root):
            continue
        try:
            rows.append(dict(file=p.resolve().relative_to(root).as_posix(), **describe(p, model)))
        except (OSError, ValueError, cv2.error, Image.DecompressionBombError):
            failures += 1
    return dict(root=str(root), rows=rows, failures=failures)


def filter_index(index, query="", **filters):
    terms = query.casefold().split()
    return [
        r
        for r in index["rows"]
        if all(r[k] == v for k, v in filters.items() if v is not None)
        and all(t in r["file"].casefold() for t in terms)
    ]
