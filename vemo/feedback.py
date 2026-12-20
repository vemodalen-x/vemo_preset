"""Series-specific choices and conservative transfer of same-frame tonal differences."""

from statistics import median

import cv2
import numpy as np

from .taste import SIDES, recipe, recommended


def theme_name(series):
    # A series may include a descriptive subtitle following the slash.
    category = series.split("/", 1)[0].strip()
    return {"日系": "小清新", "港风": "复古港风", "试片": ""}.get(category, category)


def eligible(votes, theme):
    scoped = [v for v in votes if v.get("style") in SIDES and v.get("theme", "") == theme_name(theme)]
    if scoped:
        return scoped
    return [v for v in votes if v.get("style") in SIDES and not v.get("theme")]


def signature(image, regions):
    """Same framing across candidates. Measure gray percentiles and optional central face Lab."""
    proxy = image.copy()
    proxy.thumbnail((640, 640))
    rgb = np.asarray(proxy.convert("RGB"))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    values = np.percentile(gray, [10, 50, 90]).round(2).tolist()
    if regions:
        x, y, w, h = max(regions, key=lambda r: r[2] * r[3])
        height, width = gray.shape
        face = rgb[
            max(0, int((y - h * 0.26) * height)) : int((y + h * 0.26) * height),
            max(0, int((x - w * 0.26) * width)) : int((x + w * 0.26) * width),
        ]
        if min(face.shape[:2]) >= 4:
            lab = cv2.cvtColor(face, cv2.COLOR_RGB2LAB)
            values.extend((np.median(lab.reshape(-1, 3), axis=0) - [0, 128, 128]).tolist())
    return values


def valid_signatures(tones):
    if not isinstance(tones, dict) or set(tones) != set(SIDES):
        return False
    for vector in tones.values():
        if not isinstance(vector, list) or len(vector) not in (3, 6):
            return False
        if any(type(x) not in (int, float) or not -128 <= x <= 255 for x in vector):
            return False
        if not 0 <= vector[0] <= vector[1] <= vector[2]:
            return False
    return True


def record(vote, frame, previous):
    row = dict(
        scene=vote["scene"],
        style=vote["style"],
        reason=vote["reason"],
        theme=theme_name(vote.get("series", "")),
    )
    # Keep matched measurements on re-votes of older, externally finished decks.
    tones = frame.get("tones", previous.get("tones"))
    if valid_signatures(tones):
        row["tones"] = tones
    return row


def differences(votes):
    """Compare a winner only with its own alternatives."""
    shifts = [[] for _ in range(6)]
    for v in votes:
        style = v.get("style")
        tones = v.get("tones")
        if style not in SIDES or not valid_signatures(tones):
            continue
        win = tones[style]
        a, b = [tones[name] for name in SIDES if name != style]
        for col, x, y, z in zip(shifts, win, a, b):
            col.append(x - (y + z) / 2)
    return shifts


def observed_shifts(votes):
    """A few relative wins give only a small correction to the paired RAW/JPG profile."""
    result = []
    for values, limit in zip(differences(votes), (4, 9, 6, 10, 4, 4)):
        count = len(values)
        offset = max(-limit, min(limit, median(values))) if count >= 3 else 0
        result.append(round(offset * count / (count + 5), 2))
    return result


def finish_recipe(prediction, style, strength, depth, votes):
    """Keep the photographer's paired edits as the base. Save the response in each recipe."""
    auto = style not in SIDES
    direction = recommended(votes, prediction["scene"]) if auto else style
    value = recipe(prediction, direction, strength)
    if auto:
        value["learned"]["automatic"] = True
    if depth:
        if not 0 <= depth <= 100:
            raise ValueError("影调层次必须在 0 到 100 之间")
        shifts = observed_shifts(votes) if auto else [0] * 6
        value["learned"]["tone"] = dict(depth=depth, shifts=shifts)
    return value


def shape_light(source, developed, lum, tone, amount):
    """Protect the ends of the source scale. Change the midtone slope without a lifted black floor."""
    strength = tone["depth"] * 0.01 * amount
    low, mid, high = tone["shifts"][:3]
    # Preserve the last few levels of a white garment even if the earlier global pass clipped them.
    left = np.clip(1 - lum * 2, 0, 1)
    right = np.clip(lum * 2 - 1, 0, 1)
    delta = low * left + mid * (1 - left - right) + high * right
    bell = 4 * lum * (1 - lum)
    # Preserve existing recovery of bright fabric and shadow detail. Only attenuate
    # corrections pushing farther toward the nearest endpoint.
    change = developed - source
    edge = np.where(change > 0, right**4, left**4)
    # A strong lift can already have placed an input midtone near paper white.
    # Fade the added contrast against both source and developed brightness.
    output_lum = developed.mean(axis=2, keepdims=True) / 255
    headroom = np.minimum(1 - np.maximum(output_lum, lum), np.minimum(output_lum, lum))
    fade = np.clip((headroom - 0.04) / 0.16, 0, 1)
    curve = (28 * (lum - 0.44) + delta) * bell * fade
    response = change * (1 - strength * edge) + curve * strength
    # Scale the correction equally in all channels so saturated colors retain hue.
    room = np.where(response >= 0, 255 - source, source) / np.maximum(1e-4, np.abs(response))
    room = np.where(np.abs(response) < 1e-4, 1, room)
    limit = np.minimum(1, room.min(axis=2, keepdims=True))
    # Constrain only the new adjustment. Suppressing an entire pixel's change
    # because one channel is at the gamut boundary would undo highlight recovery.
    constrained = source + response * (1 + (limit - 1) * strength)
    excess = constrained - developed
    bright = np.clip((lum - 0.80) / 0.16, 0, 1)
    dark = np.clip((0.20 - lum) / 0.16, 0, 1)
    return constrained - np.maximum(excess, 0) * bright - np.minimum(excess, 0) * dark
