import html
import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .develop import develop
from .images import SRGB, read
from .util import check_cancel, fingerprint, uid

IG = "Instagram"
RED = "小红书"


def captions(platform, theme, facts, n, angle="作品展示", english=False):
    story = facts.get("故事", "")
    city = facts.get("城市", "")
    service = facts.get("服务", "")
    invite = facts.get("行动", "")
    if platform == IG:
        c = dict(
            首句=f"{city} · {theme}".strip(" ·"),
            故事=story,
            结尾=invite,
            标签="#" + "".join(theme.split()) + " #Photography",
        )
        if english:
            c.update(
                首句="A photo story · " + theme,
                结尾="Which frame stayed with you?",
                标签="#Photography #PhotoSeries",
            )
        if n > 1:
            c["首句"] += f"  ·  01 / {n:02}"
        return c
    opening = {
        "作品展示": "从这一张开始，看完一组照片。",
        "拍摄经验": "同一组照片，怎么选片才有节奏？",
        "同城约拍": f"喜欢{theme}的你，最想试哪一种画面？",
    }[angle]
    return {
        "标题": f"{city}{theme}｜{angle}",
        "封面文字": theme,
        "开头": opening,
        "正文": story,
        "经验": "选片时，把相似的画面放在一起比较，再穿插不同景别。" if angle == "拍摄经验" else "",
        "结尾": invite or "你更喜欢第几张？",
        "话题": " ".join("#" + "".join(t.split()) for t in [theme, service, city] if t.strip()),
    }


def copy_text(fields):
    order = ("首句", "故事", "标题", "开头", "正文", "经验", "结尾", "标签", "话题")
    return "\n\n".join(fields[k].strip() for k in order if fields.get(k, "").strip())


def font(size):
    for p in [
        Path(os.getenv("WINDIR", r"C:\Windows")) / "Fonts/msyh.ttc",
        Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    ]:
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default(size)


def social_image(im, ratio, anchor=0.5, title=""):
    if not 0.5 <= ratio <= 2 or not 0 <= anchor <= 1:
        raise ValueError("无效裁切")
    out = ImageOps.fit(
        im, (1080, round(1080 / ratio)), Image.Resampling.LANCZOS, centering=(anchor, anchor)
    )
    if title:
        d = ImageDraw.Draw(out)
        size = 80
        while size > 25 and d.textlength(title, font=font(size)) > 908:
            size -= 2
        if d.textlength(title, font=font(size)) > 908:
            raise ValueError("封面文字过长")
        d.text(
            (86, 0.12 * out.height),
            title,
            font=font(size),
            fill="white",
            stroke_width=3,
            stroke_fill="#191d22",
        )
    return out


def compose(im, draft, index, original=None):
    """One rendering path for thumbnail, final approval, manual pack and direct posting."""
    ratio = draft.get("ratio", 0.8)
    anchor = draft.get("anchor", 0.5)
    out = social_image(im, ratio, anchor)
    w, h = out.size
    layout = draft.get("layout")
    if layout == "split":
        if original is None:
            raise ValueError("需要原图生成对比")
        out = Image.new("RGB", (w, h))
        for n, src in enumerate((original, im)):
            half = ImageOps.fit(src, (w // 2, h), Image.Resampling.LANCZOS, centering=(anchor, anchor))
            out.paste(half, (w * n // 2, 0))
        draw = ImageDraw.Draw(out)
        draw.line((w // 2, 0, w // 2, h), fill="white", width=4)
        for n, title in enumerate(("原片", "成片")):
            draw.text(
                (w * n // 2 + 36, h - 86),
                title,
                font=font(38),
                fill="white",
                stroke_width=2,
                stroke_fill="black",
            )
    if layout == "palette":
        swatches = out.resize((128, 128)).quantize(5)
        palette = swatches.getpalette()
        colors = [
            tuple(palette[i * 3 : i * 3 + 3]) for _, i in sorted(swatches.getcolors(), reverse=True)
        ]
        draw = ImageDraw.Draw(out)
        for i, rgb in enumerate(colors):
            x = w * i // len(colors)
            draw.rectangle((x, h - 145, w * (i + 1) // len(colors), h), fill=rgb)
            draw.text(
                (x + 22, h - 70),
                "#%02X%02X%02X" % rgb,
                font=font(28),
                fill="black" if sum(rgb) > 400 else "white",
            )
    if index == 0:
        cover = draft.get("cover", {})
        title = (
            draft["fields"].get("封面文字", "")
            if draft.get("platform") == RED
            else cover.get("text", "")
        )
        if title:
            if "\n" in title:
                raise ValueError("封面文字仅支持一行")
            size = cover.get("size", 76)
            draw = ImageDraw.Draw(out, "RGBA")
            while size > 26 and draw.textlength(title, font=font(size)) > 890:
                size -= 2
            if draw.textlength(title, font=font(size)) > 890:
                raise ValueError("请缩短封面文字")
            lower = cover.get("bottom", False)
            y = h - 185 - size if lower else round(0.1 * h)
            if cover.get("band"):
                draw.rounded_rectangle(
                    (55, y - 16, 1025, y + size + 45), radius=20, fill=(12, 16, 20, 174)
                )
            draw.text(
                (85, y),
                title,
                font=font(size),
                fill=cover.get("color", "#FFFFFF"),
                stroke_width=3,
                stroke_fill="#16171b",
            )
    return out


def export(
    folder,
    photos,
    s,
    order,
    platform=None,
    fields=None,
    ratio=0.8,
    anchor=0.5,
    progress=lambda *a: None,
    cancel=None,
    draft=None,
    allow_before=False,
):
    if not order or len(set(order)) != len(order):
        raise ValueError("请先选择不重复的照片")
    if any(not s["edits"].get(k, {}).get("rights") for k in order):
        raise ValueError("仅可导出已获展示授权的照片")
    if draft and draft.get("layout") == "split" and not allow_before:
        raise ValueError("原片对比需单独确认展示原片")
    name = (platform or "Portfolio") + "-" + uid()[:10]
    dest = Path(folder) / name
    temp = dest.with_name("." + name + ".partial")
    temp.mkdir()
    files = []
    grid = Image.new("RGB", (1080, ((len(order) + 2) // 3) * 410), "#121416")
    draw = ImageDraw.Draw(grid)
    body = []
    try:
        for i, k in enumerate(order):
            check_cancel(cancel)
            progress(i, len(order), "生成成片")
            im = develop(photos[k], k, s, cancel=cancel)
            if platform:
                layout = {
                    **(draft or {}),
                    "ratio": ratio,
                    "anchor": anchor,
                    "fields": fields,
                    "platform": platform,
                }
                before = None
                if layout.get("layout") == "split":
                    if fingerprint(photos[k]["path"]) != k:
                        raise ValueError("原片已改变")
                    before = read(photos[k]["path"])
                im = compose(im, layout, i, before)
            else:
                im.thumbnail((3000, 3000), Image.Resampling.LANCZOS)
            file = f"{i + 1:02}.jpg"
            im.save(temp / file, quality=94, icc_profile=SRGB, subsampling=0)
            files.append(dest / file)
            x, y = (i % 3) * 360, (i // 3) * 410
            im.thumbnail((340, 365))
            grid.paste(im, (x + (360 - im.width) // 2, y + (370 - im.height) // 2))
            draw.text((x + 15, y + 374), str(i + 1).zfill(2), fill="white", font=font(17))
            alt = html.escape(s["edits"].get(k, {}).get("alt", "作品 " + str(i + 1)), quote=True)
            body.append(
                f'<figure><a href="{file}"><img loading="lazy" alt="{alt}" src="{file}"></a><figcaption>{alt}</figcaption></figure>'
            )
        check_cancel(cancel)
        if platform:
            (temp / "文案.txt").write_text(copy_text(fields), encoding="utf-8")
            (temp / "发布清单.txt").write_text(
                "请按编号上传，核对账号、顺序、公开范围及文案。发布成功后登记链接。\n"
                + "\n".join(
                    f"{i + 1:02}.jpg  " + s["edits"].get(k, {}).get("alt", "")
                    for i, k in enumerate(order)
                ),
                encoding="utf-8",
            )
        else:
            grid.save(temp / "contact.jpg", quality=92, icc_profile=SRGB)
            brand = {k: html.escape(v) for k, v in s["brand"].items()}
            title = brand.get("系列") or html.escape(s["theme"])
            header = f"<h1>{title}</h1><p>{brand.get('摄影师', '')}　{brand.get('城市', '')}</p><p>{brand.get('简介', '')}</p>"
            page = (
                """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>"""
                + title
                + """</title><style>body{background:#111416;color:#eee;margin:6vw auto;width:88%;font:16px/1.65 system-ui}h1{font-size:clamp(34px,6vw,82px);margin:0}p{white-space:pre-wrap}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(320px,100%),1fr));gap:3vw 2vw;margin:5vw 0}figure{margin:0}img{width:100%;display:block}figure:first-child{grid-column:1/-1}figure:first-child img{max-height:80vh;object-fit:contain}figcaption{padding-top:10px;color:#aaa}</style>"""
                + header
                + "<main>"
                + "".join(body)
                + "</main><footer>"
                + brand.get("公开联系", "")
                + "</footer></html>"
            )
            (temp / "index.html").write_text(page, encoding="utf-8")
        temp.rename(dest)
    except BaseException:
        import shutil

        shutil.rmtree(temp, ignore_errors=True)
        raise
    return dest, files
