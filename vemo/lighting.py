"""Scale-independent local contrast and restrained color separation for portraits."""

from math import exp, log

import cv2
import numpy as np
from PIL import Image

from .feedback import measure_rgb


def light_proxy(image):
    high = isinstance(image, np.ndarray)
    w, h = image.shape[1::-1] if high else image.size
    size = min(1, 850 / max(w, h))
    target = (max(1, round(w * size)), max(1, round(h * size)))
    if high:
        return cv2.resize(image, target, interpolation=cv2.INTER_AREA).astype(np.float32) / 257
    return np.asarray(image.resize(target, Image.Resampling.BOX), dtype=np.float32)


def luminance_guide(pixels):
    """Compute once for the whole image, not per stripe."""
    gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    return cv2.GaussianBlur(gray, (0, 0), max(1.2, min(gray.shape) * 0.018))


def _offset(current, target):
    # Log odds give a smooth exposure change with fixed endpoints.
    def odds(x):
        x = min(233, max(22, x))
        return x / (255 - x)

    return log(odds(target) / odds(current))


def exposure_plan(proxy, recipe):
    """Measure the actual input. A RAW decode can differ from the embedded preview."""
    prefs = recipe["learned"]
    strength = recipe["amount"] * prefs["tone"]["depth"] * 0.0001
    regions = prefs["regions"] if recipe.get("protect", True) else []
    goals = prefs["targets"]
    stats = measure_rgb(np.rint(proxy).astype(np.uint8), regions)
    middle = _offset(stats[1], goals[0])
    # A bright window or a dark backdrop alone should not determine exposure.
    upper = _offset(stats[2], goals[1])
    # Keep a naturally low-key photograph dark if its highlights already match.
    if middle > 0:
        middle = min(middle, max(0, upper) + 0.85)
    ambient = min(1.8, max(-0.45, 0.65 * middle + 0.35 * upper)) * strength
    face = 0
    tint = np.zeros(3, np.float32)
    if len(stats) == 6 and len(goals) == 5:
        face = min(1.28, max(-0.6, _offset(stats[3], goals[2]) - ambient)) * strength
        red, yellow = np.clip(np.subtract(goals[3:], stats[4:]), -12, 12) * strength
        tint[:] = [red, -red * 0.55, -yellow * 1.3]
    return exp(ambient), exp(min(1.36, ambient + face)), tint


def balance_light(pixels, plan, skin):
    """Apply a monotone shoulder and toe, avoiding a hard cut at the face boundary."""
    ambient, face, tint = plan
    gain = ambient + (face - ambient) * skin
    level = np.clip(cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)[:, :, None] / 255, 0, 1)
    mapped = level * gain / (1 + level * (gain - 1))
    change = (mapped - level) * 255
    shift = change + skin * tint * (4 * mapped * (1 - mapped))
    # Retain some reflected color when opening up shadows, especially on skin.
    chroma = pixels - level * 255
    shift += np.clip(change / 235, 0, 0.38) * chroma
    return add_bounded(pixels, shift)


def add_bounded(output, effect):
    room = np.where(effect > 0, 255 - output, output)
    ratio = np.where(np.abs(effect) < 1e-4, 1, np.clip(room / np.maximum(np.abs(effect), 1e-4), 0, 1))
    return output + effect * ratio.min(axis=2, keepdims=True)


def face_mask(regions, w, h, y, count, *, broad=False):
    """Bound overlapping face corrections and avoid treating an empty region as a face."""
    mask = np.zeros((count, w), np.float32)
    for cx, cy, fw, fh in regions:
        radius = fh * 2.4 if broad else fh
        if fw <= 0 or fh <= 0 or (cy + radius) * h < y or (cy - radius) * h > y + count:
            continue
        dx = ((np.arange(w, dtype=np.float32) / w - cx) / fw) ** 2
        dy = (np.arange(y, y + count, dtype=np.float32) / h - cy) / fh
        if broad:
            # A gentler falloff below the jaw blends into the neck.
            dist = dx[None, :] + (np.where(dy > 0, dy * 0.68, dy) ** 2)[:, None]
            weight = np.maximum(0, 1 - dist * 0.39) ** 3
        else:
            weight = np.clip(1.5 - 2.9 * (dx[None, :] + (dy**2)[:, None]), 0, 1)
        np.maximum(mask, weight, out=mask)
    return mask[:, :, None]


def finish_light(source, output, recipe, guide, y, w, h, skin):
    prefs = recipe["learned"]
    look = prefs["light"]
    strength = recipe["amount"] * 0.0001
    clear = look["clarity"] * strength
    film = look["cinema"] * strength
    # Working in luma separates changes in local texture from skin hue.
    luma = cv2.cvtColor(source, cv2.COLOR_RGB2GRAY)[:, :, None]
    level = np.clip(luma / 255, 0, 1)
    middle = 4 * level * (1 - level)
    effect = np.zeros_like(output)
    if clear:
        gh, gw = guide.shape
        xx = (np.arange(w, dtype=np.float32) + 0.5) * (gw / w) - 0.5
        yy = (np.arange(y, y + len(source), dtype=np.float32) + 0.5) * (gh / h) - 0.5
        grid = cv2.merge(np.meshgrid(xx, yy))
        local = cv2.remap(guide, grid, None, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        difference = luma - local[:, :, None]
        # Taper off at hard edges to avoid halos at the hairline and railings.
        detail = difference * np.exp(-((difference / 25) ** 2))
        effect += clear * (1 - 0.78 * skin) * (0.50 * detail + 14 * (level - 0.43)) * middle
    if film:
        low = np.clip((0.52 - level) * 2, 0, 1)
        high = np.clip((level - 0.45) * 2, 0, 1)
        cool = np.array([-7, 1, 9], dtype=np.float32)
        warm = np.array([7, 1, -6], dtype=np.float32)
        cast = low * cool + high * warm
        # Preserve neutral fabric and the color of light reflected on skin.
        chroma = np.ptp(source, axis=2, keepdims=True)
        white = np.clip((level - 0.58) * 3.2, 0, 1) * np.clip(1 - chroma / 46, 0, 1)
        cast *= 1 - white
        color = source - luma
        temper = np.clip((chroma - 30) / 78, 0, 1)
        effect += film * (1 - 0.90 * skin) * middle * (cast - 0.15 * temper * color)
    # Keep the earlier recovery of shadows and whites. Limit the entire vector
    # by available channel headroom to avoid changing hue at the gamut boundary.
    guard = np.clip((np.minimum(level, 1 - level) - 0.045) / 0.14, 0, 1)
    return add_bounded(output, effect * guard)
