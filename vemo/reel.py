"""Local 9:16 photo reel export. No external services, no embedded camera metadata."""

import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from .develop import develop
from .output import font
from .util import check_cancel, uid


def portrait_frame(im, index, total, caption):
    frame = ImageOps.fit(im, (1080, 1920)).filter(ImageFilter.GaussianBlur(55))
    draw = ImageDraw.Draw(frame, "RGBA")
    draw.rectangle((0, 0, 1080, 1920), fill=(0, 0, 0, 105))
    image = ImageOps.contain(im, (980, 1360), Image.Resampling.LANCZOS)
    frame.paste(image, ((1080 - image.width) // 2, 918 - image.height // 2))
    draw.text((80, 140), f"{index + 1:02}   /   {total:02}", font=font(36), fill="#FFFFFF")
    for i in range(total):
        x = 80 + 920 * i / total
        draw.rectangle(
            (x, 1620, x + 920 / total - 6, 1626), fill="#ffd195" if i <= index else "#777777"
        )
    if caption:
        s = 58
        while s > 24 and draw.textlength(caption, font=font(s)) > 880:
            s -= 2
        if draw.textlength(caption, font=font(s)) > 880:
            raise ValueError("请缩短短片标题")
        draw.text((80, 1670), caption, font=font(s), fill="#FFFFFF")
    return frame


def render_reel(
    folder, photos, state, ids, caption, seconds, encoder, progress=lambda *args: None, cancel=None
):
    if not 2 <= len(ids) <= 20 or len(set(ids)) != len(ids) or not 1 <= seconds <= 5:
        raise ValueError("请选 2–20 张，每张 1–5 秒")
    if not all(state["edits"].get(k, {}).get("rights") for k in ids):
        raise ValueError("请先在作品集中确认全部使用照片的展示权")
    exe = Path(encoder).resolve(strict=True)
    if exe.name.lower() not in ("ffmpeg", "ffmpeg.exe"):
        raise ValueError("请选择 FFmpeg 可执行文件")
    folder = Path(folder)
    final = folder / ("Vemo-" + uid()[:10] + ".mp4")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        temp = Path(tmp)
        for i, k in enumerate(ids):
            check_cancel(cancel)
            progress(i, len(ids) + 1, "生成竖屏画面")
            im = develop(photos[k], k, state, cancel=cancel)
            portrait_frame(im, i, len(ids), caption).save(temp / f"{i:03}.jpg", quality=95)
        progress(len(ids), len(ids) + 1, "编码 H.264")
        length = seconds * len(ids)
        filt = f"fps=24,fade=t=in:d=0.25,fade=t=out:st={length - 0.35}:d=0.35"
        args = [
            str(exe),
            "-nostdin",
            "-loglevel",
            "error",
            "-framerate",
            f"1/{seconds}",
            "-i",
            "%03d.jpg",
            "-vf",
            filt,
            "-t",
            str(length),
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "result.mp4",
        ]
        with (temp / "encoder.log").open("wb") as log:
            with subprocess.Popen(
                args,
                cwd=temp,
                stdout=subprocess.DEVNULL,
                stderr=log,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ) as proc:
                while proc.poll() is None:
                    if cancel and cancel():
                        proc.kill()
                        raise InterruptedError("已取消短片")
                    try:
                        proc.wait(timeout=0.2)
                    except subprocess.TimeoutExpired:
                        continue
                if proc.returncode:
                    raise RuntimeError("编码未完成，请确认 FFmpeg 含 libx264 并检查磁盘空间")
        check_cancel(cancel)
        (temp / "result.mp4").rename(final)
    return final
