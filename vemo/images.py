"""Read-only decoders and deterministic, thumbnail-scale observations."""

import hashlib
import math
from io import BytesIO
from pathlib import Path
from struct import pack

import cv2
import exifread
import numpy as np
import rawpy
from PIL import Image, ImageCms, ImageOps

RAW = {".cr2", ".cr3", ".nef", ".arw", ".dng", ".raf", ".orf", ".rw2", ".pef"}
SUPPORTED = RAW | {".jpg", ".jpeg", ".tif", ".tiff", ".png"}
RAW_PREVIEW_VERSION = 2


def stable_icc(profile):
    # ICC header dateTimeNumber, bytes 24..35. LittleCMS creates the same
    # sRGB transform with a different creation time on every launch.
    return profile[:24] + pack(">6H", 2000, 1, 1, 0, 0, 0) + profile[36:]


SRGB = stable_icc(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
SRGB_HASH = hashlib.sha256(SRGB).hexdigest()
cv2.setNumThreads(2)


def metadata(path):
    fields = {
        "时间": "EXIF DateTimeOriginal",
        "机型": "Image Model",
        "镜头": "EXIF LensModel",
        "焦距": "EXIF FocalLength",
        "快门": "EXIF ExposureTime",
        "光圈": "EXIF FNumber",
        "ISO": "EXIF ISOSpeedRatings",
        "方向": "Image Orientation",
    }
    try:
        with open(path, "rb") as file:
            tags = exifread.process_file(file, details=False, extract_thumbnail=False)
        return {k: str(tags[t])[:120] for k, t in fields.items() if t in tags}
    except Exception:
        return {}


def convert(im):
    icc = im.info.get("icc_profile")
    im = ImageOps.exif_transpose(im)
    if icc and icc != SRGB:
        im = ImageCms.profileToProfile(
            im, BytesIO(icc), ImageCms.createProfile("sRGB"), outputMode="RGB"
        )
    out = im.convert("RGB")
    out.info.clear()
    return out


def read(path, side=None):
    path = Path(path)
    im = None
    if path.suffix.lower() in RAW:
        with path.open("rb") as fp, rawpy.imread(fp) as raw:
            if side:
                try:
                    thumb = raw.extract_thumb()
                    flip = raw.sizes.flip
                    if thumb.format == rawpy.ThumbFormat.JPEG:
                        with Image.open(BytesIO(thumb.data)) as src:
                            # convert() applies the embedded orientation, including
                            # mirrored EXIF values. LibRaw's flip is a fallback.
                            if src.getexif().get(274) in range(2, 9):
                                flip = 0
                            im = convert(src)
                    else:
                        im = Image.fromarray(thumb.data)
                    if max(im.size) < min(540, side):
                        im = None
                    elif flip in (3, 5, 6):
                        im = im.rotate({3: 180, 5: 90, 6: -90}[flip], expand=True)
                except (rawpy.LibRawError, OSError, ValueError):
                    im = None
            if im is None:
                im = Image.fromarray(
                    raw.postprocess(
                        use_camera_wb=True, half_size=bool(side), output_color=rawpy.ColorSpace.sRGB
                    )
                )
    else:
        with Image.open(path) as source:
            if side:
                source.draft("RGB", (side, side))
            im = convert(source)
    if side:
        im.thumbnail((side, side), Image.Resampling.LANCZOS)
    return im


def visual_metrics(gray, hsv, energy):
    """Spatial and tonal measurements, all normalized to a scale of 0 to 100."""
    h, w = gray.shape
    p10, p90 = np.percentile(gray, [10, 90])
    # Long straight runs, not object outlines or differences in scene depth.
    edges = cv2.Canny(gray, 60, 160)
    lines = cv2.HoughLinesP(
        edges,
        1,
        np.pi / 180,
        max(10, round(0.11 * min(h, w))),
        minLineLength=max(8, 0.26 * min(w, h)),
        maxLineGap=4,
    )
    length = 0
    if lines is not None:
        length = sum(math.hypot(x1 - x0, y1 - y0) for x0, y0, x1, y1 in lines[:, 0])
    texture = np.maximum(energy - 0.05, 0)
    border = np.concatenate((texture[0], texture[-1], texture[1:-1, 0], texture[1:-1, -1]))
    # Occupancy of coarse regions. A textureless photo should not count as a complex frame.
    blocks = texture.reshape(3, 4, 3, 4).mean(axis=(1, 3))
    valid = (hsv[:, :, 1] >= 55) & (hsv[:, :, 2] >= 42)
    hues = np.bincount(hsv[:, :, 0][valid] // 15, minlength=12)
    return {
        "明暗跨度": round((p90 - p10) * 100 / 255),
        "长线": min(100, round(25 * length / max(w, h))),
        "色相丰富": min(100, round(100 * np.count_nonzero(hues >= h * w * 0.025) / 6)),
        "分区纹理": round(100 * float((blocks >= max(1.0, 0.5 * texture.mean())).mean())),
        "边缘干净": max(0, round(100 - 50 * float(border.mean() / max(1.0, texture.mean())))),
    }


def features(im):
    im = im.copy()
    im.thumbnail((384, 384))
    a = np.asarray(im)
    gray = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    if min(h, w) < 12:
        raise ValueError("图像尺寸过小")
    hsv = cv2.cvtColor(a, cv2.COLOR_RGB2HSV)
    sat = hsv[:, :, 1].mean()
    lap = cv2.Laplacian(gray, cv2.CV_32F)
    strength = np.abs(lap)
    energy = cv2.resize(strength, (12, 12), interpolation=cv2.INTER_AREA) + 0.05
    y, x = np.indices(energy.shape)
    cx, cy = [round(float(((p + 0.5) * energy).sum() / energy.sum() / 12), 3) for p in (x, y)]
    focus = math.log1p(float(np.mean(lap**2)))
    clipping = float(((gray >= 251) | (gray < 5)).mean())
    empty = float((energy < energy.mean() * 0.45).mean())
    # Robust high frequency estimate on flat areas only.
    flat = cv2.GaussianBlur(strength, (7, 7), 0) <= np.percentile(strength, 50)
    noise = float(np.median(strength[flat])) if flat.any() else 0
    technical = np.clip(21 + 10 * focus - 64 * clipping - max(0, noise - 9), 0, 100)
    comp = np.clip(
        95 - 120 * math.hypot(cx - 0.5, cy - 0.5) - 50 * abs(empty - 0.35) - max(0, 4 - focus) * 10,
        0,
        100,
    )
    small = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    bits = np.packbits(small[:, 1:] > small[:, :-1]).tobytes().hex()
    hist = im.resize((72, 72)).quantize(colors=4)
    palette = hist.getpalette()
    colors = [
        "#%02x%02x%02x" % tuple(palette[i * 3 : i * 3 + 3])
        for count, i in sorted(hist.getcolors(), reverse=True)
    ]
    mean = np.mean(a, axis=(0, 1)).astype(int).tolist()
    return dict(
        rgb=mean,
        visual=visual_metrics(gray, hsv, energy),
        palette=colors,
        brightness=round(float(gray.mean())),
        sat=round(float(sat)),
        center=[cx, cy],
        empty=round(empty, 3),
        top=round(float((energy[:4] < energy.mean() * 0.55).mean()), 3),
        focus=round(focus, 2),
        clip=round(clipping, 3),
        noise=round(noise, 1),
        hash=bits,
        ratio=round(w / h, 3),
        tech=round(float(technical)),
        comp=round(float(comp)),
    )


def distance(a, b):
    return math.dist(a["rgb"], b["rgb"])


def similar(a, b):
    return (
        (int(a["hash"], 16) ^ int(b["hash"], 16)).bit_count() <= 6
        and distance(a, b) < 42
        and abs(a["ratio"] - b["ratio"]) < 0.12
    )


def grid(im, cols=3, rows=0, bounds=None, exclude=()):
    if not 1 <= cols <= 12 or not 0 <= rows <= 30:
        raise ValueError("无效的行列数")
    dx = dy = 0
    if bounds:
        if not (0 <= bounds[0] < bounds[2] <= im.width and 0 <= bounds[1] < bounds[3] <= im.height):
            raise ValueError("裁切越界")
        dx, dy = bounds[:2]
        im = im.crop(bounds)
    elif cols > 1:
        # Detect uniform app chrome above and below image rows.
        values = np.array(im.convert("L").resize((160, im.height)))
        busy = np.where(values.std(axis=1) > 26)[0]
        if len(busy):
            bands = np.split(busy, np.where(np.diff(busy) > max(6, im.height // 35))[0] + 1)
            main = max(bands, key=len)
            if len(main) > im.height * 0.5:
                dy = int(main[0])
                im = im.crop((0, dy, im.width, int(main[-1]) + 1))
    rows = rows or max(1, min(30, round(im.height / (im.width / cols))))
    cells = []
    for i in range(rows * cols):
        if i + 1 in exclude:
            continue
        r, c = divmod(i, cols)
        w, h = im.width / cols, im.height / rows
        b = (
            round(c * w + 0.03 * w),
            round(r * h + 0.03 * h),
            round((c + 1) * w - 0.03 * w),
            round((r + 1) * h - 0.03 * h),
        )
        cell = im.crop(b)
        cells.append(
            dict(index=i + 1, box=[b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy], **features(cell))
        )
    if not cells:
        raise ValueError("至少保留一个参考格")
    return cells
