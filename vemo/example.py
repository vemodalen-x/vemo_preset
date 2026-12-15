"""Reproducible demo illustrations. Never present them as photographed work."""

import random
from pathlib import Path

from PIL import Image, ImageDraw


def sample(folder):
    rng = random.Random(702)
    root = Path(folder)
    for sc, (sky, base, light) in enumerate(
        [
            ("#073749", "#111d31", "#ff9566"),
            ("#bcdee0", "#387774", "#fff6d5"),
            ("#d59675", "#4a3940", "#ffdc8d"),
        ]
    ):
        path = root / ["蓝调街角", "海边清晨", "日落之后"][sc]
        path.mkdir(exist_ok=True, parents=True)
        for i in range(10):
            w, h = (850, 680) if i % 3 == 1 else (680, 850)
            im = Image.new("RGB", (w, h), sky)
            draw = ImageDraw.Draw(im)
            x, y = rng.randrange(60, w - 60), rng.randrange(115, 380)
            r = rng.randrange(60, 155)
            draw.ellipse((x - r, y - r, x + r, y + r), fill=light)
            if sc == 1:
                for j in range(7):
                    y = 450 + j * 50
                    draw.polygon(
                        [(0, y + 80), (rng.randrange(w), y - 100), (w, y + 80), (w, h), (0, h)],
                        fill=(38, 155 - j * 12, 146 - j * 9),
                    )
            else:
                for x in range(-40, w, 100):
                    y = rng.randrange(210, 620)
                    draw.rectangle((x, y, x + 96, h), fill=base)
                    for j in range(y + 18, h - 60, 36):
                        if rng.random() > 0.5:
                            draw.rectangle((x + 9, j, x + 30, j + 12), fill=light)
            x = rng.randrange(110, w - 90)
            draw.line((x, h - 420, x, h), fill="#101a27", width=8)
            draw.arc((x - 128, h - 470, x, h - 342), 180, 360, fill="#101a27", width=9)
            draw.ellipse((x - 148, h - 420, x - 108, h - 380), fill="#ffe6a7")
            ex = Image.Exif()
            ex[271] = "Vemo example"
            im.save(path / f"sample-{i:02}.jpg", quality=94, exif=ex)
    return root
