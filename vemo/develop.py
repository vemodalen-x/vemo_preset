"""Non-destructive recipes. Local tone mapping is an approximation of Camera Raw."""

import hashlib
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import cv2
import numpy as np
import rawpy
import tifffile
from defusedxml.ElementTree import parse
from PIL import Image, ImageDraw

from .bridge import LIMITS
from .feedback import shape_light
from .images import RAW, SRGB, read, stable_icc
from .lighting import (
    balance_light,
    exposure_plan,
    face_mask,
    finish_light,
    light_proxy,
    luminance_guide,
)
from .util import check_cancel, fingerprint, uid

STYLES = {
    "复古港风": dict(
        Contrast2012=29,
        Highlights2012=-32,
        Shadows2012=10,
        Saturation=-9,
        Vibrance=14,
        GrainAmount=24,
        PostCropVignetteAmount=-20,
        SplitToningShadowHue=178,
        SplitToningShadowSaturation=22,
        SplitToningHighlightHue=34,
        SplitToningHighlightSaturation=30,
    ),
    "小清新": dict(
        Contrast2012=-17,
        Highlights2012=-22,
        Shadows2012=36,
        Saturation=-14,
        Vibrance=7,
        GrainAmount=5,
        PostCropVignetteAmount=0,
        SplitToningShadowHue=160,
        SplitToningShadowSaturation=11,
        SplitToningHighlightHue=53,
        SplitToningHighlightSaturation=9,
    ),
    "自然人像": dict(
        Contrast2012=8,
        Highlights2012=-25,
        Shadows2012=15,
        Saturation=-3,
        Vibrance=6,
        GrainAmount=2,
        PostCropVignetteAmount=-6,
        SplitToningShadowHue=220,
        SplitToningShadowSaturation=5,
        SplitToningHighlightHue=26,
        SplitToningHighlightSaturation=10,
    ),
}
TIPS = {
    "复古港风": "夜色与霓虹 · 青影暖光，留意偏绿肤色",
    "小清新": "窗边与日光 · 抬高暗部，留意高光",
    "自然人像": "中性柔光 · 微暖低颗粒，留意偏黄肤色",
}
CRS = "http://ns.adobe.com/camera-raw-settings/1.0/"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
XML = "adobe:ns:meta/"


def settings(recipe, f):
    amount = recipe["amount"] / 100
    if not 0 <= amount <= 1:
        raise ValueError("强度越界")
    params = recipe.get("params") or STYLES[recipe["name"]]
    ev = 0 if recipe.get("learned") else np.clip((125 - f["brightness"]) / 145, -0.45, 0.5)
    p = {k: round(v if k.endswith("Hue") else v * amount) for k, v in params.items() if k in LIMITS}
    p["Exposure2012"] = round(float((params.get("Exposure2012", 0) + ev) * amount), 2)
    return {k: max(LIMITS[k][0], min(LIMITS[k][1], v)) for k, v in p.items()}


def recipe_for(state, k):
    return state["edits"].get(k, {}).get("recipe", state["recipe"])


def export_preset(folder, name, p):
    dest = Path(folder) / ("Vemo-" + uid()[:10])
    dest.mkdir()
    for prefix, uri in (("x", XML), ("rdf", RDF), ("crs", CRS)):
        ET.register_namespace(prefix, uri)
    top = ET.Element("{" + XML + "}xmpmeta")
    node = ET.SubElement(ET.SubElement(top, "{" + RDF + "}RDF"), "{" + RDF + "}Description")
    node.set("{" + RDF + "}about", "")
    for k, v in dict(
        PresetType="Normal", UUID=uid().upper(), ProcessVersion="11.0", HasSettings="True", **p
    ).items():
        node.set("{" + CRS + "}" + k, str(v))
    alt = ET.SubElement(ET.SubElement(node, "{" + CRS + "}Name"), "{" + RDF + "}Alt")
    ET.SubElement(
        alt, "{" + RDF + "}li", {"{http://www.w3.org/XML/1998/namespace}lang": "x-default"}
    ).text = name
    ET.ElementTree(top).write(dest / "Vemo.xmp", encoding="utf-8", xml_declaration=True)
    (dest / "参数.txt").write_text(
        "在 Lightroom Classic 的修改照片模块，打开预设面板，选择导入预设，选择 Vemo.xmp。仅含显影参数，局部调整需另做。\n"
        + json.dumps(p, indent=2),
        encoding="utf-8",
    )
    return dest


def import_preset(path):
    if Path(path).stat().st_size > 2_000_000:
        raise ValueError("预设文件过大")
    params = {}
    unknown = set()
    for node in parse(path).iter():
        for field, value in list(node.attrib.items()) + [(node.tag, node.text)]:
            if not field.startswith("{" + CRS + "}"):
                continue
            k = field.split("}")[-1]
            if k in LIMITS and value:
                v = float(value)
                if not LIMITS[k][0] <= v <= LIMITS[k][1]:
                    raise ValueError(k + " 参数越界")
                params[k] = v
            elif k not in {"UUID", "Name", "PresetType", "HasSettings", "ProcessVersion", "Version"}:
                unknown.add(k)
    if not params:
        raise ValueError("无可用参数，请使用 Lightroom 导入")
    return params, sorted(unknown)


def hue(value):
    return cv2.cvtColor(np.float32([[[value, 1, 1]]]), cv2.COLOR_HSV2RGB)[0, 0] - 0.5


def portrait_color(pixels, output, base, lum, recipe, y, width, height):
    """Feather face adjustments in full-image coordinates, preserving shadow and fabric detail."""
    prefs = recipe["learned"]
    amount = recipe["amount"] / 100
    neutral = np.clip(1 - np.ptp(pixels, axis=2, keepdims=True) / 32, 0, 1)
    highlights = np.clip((lum - 0.62) * 3, 0, 1) * neutral
    output += (base - output) * highlights * 0.8
    red, yellow = prefs["skin"]
    lift = prefs["lift"]
    if tone := prefs.get("tone"):
        light_shift, red_shift, yellow_shift = tone["shifts"][3:]
        scale = tone["depth"] * 0.01
        lift += light_shift * scale
        red += red_shift * scale
        yellow += yellow_shift * scale
    color = np.array([red * 0.6, -red * 0.35, -yellow * 0.65], dtype=np.float32)
    for cx, cy, fw, fh in prefs["regions"]:
        if (cy + fh) * height < y or (cy - fh) * height > y + len(pixels):
            continue
        xx = ((np.arange(width, dtype=np.float32) / width - cx) / fw) ** 2
        yy = ((np.arange(y, y + len(pixels), dtype=np.float32) / height - cy) / fh) ** 2
        mask = np.clip(1.3 - 3.4 * (xx[None, :] + yy[:, None]), 0, 1)[:, :, None]
        mask *= 4 * lum * (1 - lum)
        output += mask * ((base - output) * 0.5 + (color + lift) * amount)


def render(im, recipe, f, cancel=None):
    if not recipe["amount"]:
        return im.copy()
    p = settings(recipe, f)
    high = isinstance(im, np.ndarray)
    w, h = im.shape[1::-1] if high else im.size
    target = recipe.get("target")
    wb = np.clip((np.mean(f["rgb"]) - np.array(f["rgb"])) * 0.12, -6, 6)
    learned = recipe.get("learned")
    illumination = learned.get("light") if learned else None
    adapt = learned and learned.get("targets")
    detail = illumination and illumination["clarity"]
    proxy = light_proxy(im) if detail or adapt else None
    guide = luminance_guide(proxy) if detail else None
    balance = exposure_plan(proxy, recipe) if adapt else None
    primary = []
    if balance and recipe.get("protect", True) and learned["regions"]:
        primary = [max(learned["regions"], key=lambda r: r[2] * r[3])]
    if learned:
        tint, warmth = learned["tint"]
        wb = np.array([0.8 * tint + 0.45 * warmth, -0.5 * tint, -0.9 * warmth])
    if target:
        delta = np.array(target) - np.array(f["rgb"])
        wb += np.clip((delta - delta.mean()) * 0.35, -18, 18) * recipe.get("color", 100) / 100
    wb = wb.astype("float32") * recipe["amount"] / 100
    shadow = hue(p.get("SplitToningShadowHue", 0)) * p.get("SplitToningShadowSaturation", 0) * 2.1
    light = hue(p.get("SplitToningHighlightHue", 0)) * p.get("SplitToningHighlightSaturation", 0) * 1.9
    rng = np.random.default_rng(177)
    out = np.empty_like(im) if high else Image.new("RGB", im.size)
    x = np.linspace(-1, 1, w, dtype="float32")[None, :, None] ** 2
    for y in range(0, h, 192):
        check_cancel(cancel)
        a = (
            im[y : y + 192].astype("float32") / 257
            if high
            else np.asarray(im.crop((0, y, w, min(y + 192, h))), dtype="float32")
        )
        lum = a.mean(axis=2, keepdims=True) / 255
        base = a * 2 ** (p["Exposure2012"] * 0.48)
        base += (p.get("Shadows2012", 0) * (1 - lum) ** 2 + p.get("Highlights2012", 0) * lum**2) * 0.74
        base += (lum - 0.5) * lum * (1 - lum) * p.get("Contrast2012", 0) * 5
        sat = (
            1
            + (
                p.get("Saturation", 0)
                + p.get("Vibrance", 0) * (1 - np.ptp(a, axis=2, keepdims=True) / 255)
            )
            * 0.01
        )
        b = base + (a - lum * 255) * (sat - 1) + wb + shadow * (1 - lum) ** 2 + light * lum**2
        monochrome = p.get("Saturation") == -100 and not any(
            p.get(key)
            for key in ("Vibrance", "SplitToningShadowSaturation", "SplitToningHighlightSaturation")
        )
        if monochrome:
            # Eliminate local white-balance residuals at full desaturation.
            b = np.repeat(base.mean(axis=2, keepdims=True), 3, axis=2)
        elif learned and recipe.get("protect", True):
            portrait_color(a, b, base, lum, recipe, y, w, h)
        elif recipe.get("protect", True):
            skin = (
                (a[:, :, 0] > a[:, :, 1])
                & (a[:, :, 1] > a[:, :, 2])
                & (a[:, :, 0] - a[:, :, 2] > 12)
                & (a[:, :, 0] > 70)
            )
            b[skin] = 0.7 * base[skin] + 0.3 * b[skin]
        yy = (np.arange(y, y + len(a), dtype="float32")[:, None, None] * 2 / h - 1) ** 2
        b *= 1 + (x + yy) ** 2 * p.get("PostCropVignetteAmount", 0) * 0.0025
        subject = 0
        if learned and (illumination or learned.get("paired")) and recipe.get("protect", True):
            subject = face_mask(learned["regions"], w, h, y, len(a))
        if learned and learned.get("tone"):
            b = shape_light(
                a,
                b,
                lum,
                learned["tone"],
                recipe["amount"] / 100,
                subject if learned.get("paired") else 0,
            )
        if balance:
            broad_mask = face_mask(primary, w, h, y, len(a), broad=True) if primary else 0
            b = balance_light(b, balance, broad_mask)
        if illumination:
            b = finish_light(a, b, recipe, guide, y, w, h, subject)
        b += rng.standard_normal(lum.shape, dtype="float32") * (p.get("GrainAmount", 0) * 0.18)
        if high:
            out[y : y + len(a)] = np.rint(np.clip(b, 0, 255) * 257).astype("uint16")
        else:
            out.paste(Image.fromarray(np.uint8(np.clip(b, 0, 255))), (0, y))
    return out


def retouch(im, strokes, strength):
    if not strokes or not strength:
        return im.copy()
    mask = Image.new("L", im.size)
    draw = ImageDraw.Draw(mask)
    for x, y, r, include in strokes:
        x, y, r = x * im.width, y * im.height, r * min(im.size)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=255 if include else 0)
    box = mask.getbbox()
    if not box:
        return im.copy()
    a = np.asarray(im.crop(box))
    blur = cv2.bilateralFilter(a, 9, 32, 7)
    detail = a.astype("float32") - cv2.GaussianBlur(a, (3, 3), 0.65)
    filtered = Image.fromarray(np.uint8(np.clip(blur + 0.55 * detail, 0, 255)))
    out = im.copy()
    out.paste(filtered, box, mask.crop(box).point(lambda v: v * strength / 100))
    return out


def develop(photo, k, state, side=None, cancel=None):
    e = state["edits"].get(k, {})
    source = e.get("return") or photo["path"]
    if e.get("return") and (info := e.get("return_info")):
        if info["photo"] != k or (not side and fingerprint(source) != info["sha256"]):
            raise ValueError("回传文件与已采用的版本不符，请重新核对回传")
    if not side and not e.get("return") and fingerprint(source) != k:
        raise ValueError("原片已改变，请重新扫描目录")
    if side and not e.get("return") and not Path(source).exists():
        source = photo["thumb"]
    im = read(source, side)
    if not e.get("return"):
        im = render(im, recipe_for(state, k), photo["f"], cancel)
    return retouch(im, e.get("mask"), e.get("strength", 0))


def send_tiff(photo, k, state, path, cancel=None):
    source = Path(photo["path"])
    e = state["edits"].get(k, {})
    if (
        source.suffix.lower() in RAW
        and not e.get("return")
        and not (e.get("mask") and e.get("strength"))
    ):
        if fingerprint(source) != k:
            raise ValueError("原片已改变，请重新扫描")
        with source.open("rb") as fp, rawpy.imread(fp) as raw:
            a = raw.postprocess(
                use_camera_wb=True,
                output_bps=16,
                output_color=rawpy.ColorSpace.sRGB,
                gamma=(2.4, 12.92),
            )
        rendered = render(a, recipe_for(state, k), photo["f"], cancel)
        tifffile.imwrite(path, rendered, mode="x", photometric="rgb", iccprofile=SRGB, metadata=None)
        return a.shape[1::-1], 16
    im = develop(photo, k, state, cancel=cancel)
    save_tiff(im, path)
    return im.size, 8


def save_tiff(im, path):
    with Path(path).open("xb") as fp:
        im.save(fp, format="TIFF", compression="tiff_lzw", icc_profile=SRGB)


def accept_tiff(path, size, icc_hash=None, depth=None):
    with Image.open(path) as im:
        icc = im.info.get("icc_profile") or b""
        # A 2.1 send did not persist its ICC hash. For those files only,
        # tolerate the old varying creation date and nothing else.
        valid = hashlib.sha256(icc).hexdigest() == icc_hash if icc_hash else stable_icc(icc) == SRGB
        if im.format != "TIFF" or im.size != tuple(size) or im.mode != "RGB" or not valid:
            raise ValueError("请保留送修 TIFF 原尺寸和原 sRGB 配置")
        if depth and im.tag_v2.get(258) != (depth,) * 3:
            raise ValueError(f"请保留送修 TIFF 的 {depth} 位 RGB 色深")
        im.load()
