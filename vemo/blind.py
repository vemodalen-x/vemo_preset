"""Portable, local three-way review. A package conceals labels in the UI, not cryptographically."""

import json
import random
import shutil
from pathlib import Path

from PIL import Image

from .images import SRGB
from .taste import SCENES, SIDES
from .util import atomic, check_cancel, encoded, uid

LETTERS = "ABC"
BENCHMARK = ("本人手修", "前版", "新版个人")
PASS = "都不选"
REASONS = ("光影", "肤色", "质感", "构图", "氛围", "神态")


def clean_jpeg(source):
    """Drop identifying pre-scan metadata without recompressing the Photoshop export."""
    data = Path(source).read_bytes()
    if data[:2] != b"\xff\xd8" or data[-2:] != b"\xff\xd9":
        raise ValueError("JPEG 不完整")
    output = bytearray(data[:2])
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 255:
            break
        marker = data[pos + 1]
        size = int.from_bytes(data[pos + 2 : pos + 4], "big")
        end = pos + 2 + size
        if size < 2 or end > len(data):
            break
        if marker == 0xDA:
            output.extend(data[pos:])
            return bytes(output)
        if marker not in (0xE1, 0xED, 0xFE):
            output.extend(data[pos:end])
        pos = end
    raise ValueError("无法读取 JPEG 图像数据")


def photo(folder, index, letter):
    if letter not in tuple(LETTERS) or index < 0:
        raise ValueError("无效候选")
    p = Path(folder) / "photos" / f"{index + 1:03d}-{letter}.jpg"
    if not p.resolve().is_relative_to(Path(folder).resolve()):
        raise ValueError("候选路径不在盲选包内")
    return p


def make_deck(parent, records, cancel=None, *, benchmark=False):
    """Stream one frame at a time. Inputs are trusted local paths or already-rendered RGB images."""
    key = uid()
    parent = Path(parent)
    root = parent / ("Vemo-" + key[:10])
    tmp = parent / ("." + key + ".partial")
    tmp.mkdir()
    entries = []
    try:
        (tmp / "photos").mkdir()
        for i, item in enumerate(records):
            check_cancel(cancel)
            order = list(BENCHMARK if benchmark else SIDES)
            random.SystemRandom().shuffle(order)
            if item["scene"] not in SCENES or set(item["images"]) != set(order):
                raise ValueError("每个画面需提供三种不同方向")
            entries.append(dict(series=item["series"], scene=item["scene"], order=order))
            if not benchmark and "tones" in item:
                entries[-1]["tones"] = item["tones"]
            for letter, name in zip(LETTERS, order):
                check_cancel(cancel)
                obj = item["images"][name]
                target = photo(tmp, i, letter)
                if isinstance(obj, Image.Image):
                    obj.save(target, quality=96, subsampling=0, icc_profile=SRGB)
                else:
                    with Image.open(obj) as im:
                        if im.format != "JPEG" or im.getexif().get(274, 1) != 1:
                            raise ValueError("请先将图片导出成方向正确的 JPEG")
                        im.load()
                    target.write_bytes(clean_jpeg(obj))
        if not entries:
            raise ValueError("请至少选择一张照片")
        check_cancel(cancel)
        atomic(
            tmp / "deck.json", encoded(dict(version=1, key=key, frames=entries, benchmark=benchmark))
        )
        tmp.rename(root)
        return root
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise


class Ballot:
    def __init__(self, folder):
        self.folder = Path(folder)
        content = json.loads((self.folder / "deck.json").read_text(encoding="utf8"))
        if not isinstance(content, dict) or content.get("version") != 1 or not content.get("frames"):
            raise ValueError("盲选包格式无效")
        self.frames = content["frames"]
        self.benchmark = content.get("benchmark", False) is True
        self.key = content["key"]
        if not isinstance(self.key, str) or not self.key or not isinstance(self.frames, list):
            raise ValueError("盲选包标识无效")
        for i, row in enumerate(self.frames):
            if (
                not isinstance(row.get("order"), list)
                or sorted(row["order"]) != sorted(BENCHMARK if self.benchmark else SIDES)
                or row["scene"] not in SCENES
                or not isinstance(row["series"], str)
            ):
                raise ValueError("候选信息无效")
            if not all(photo(folder, i, k).is_file() for k in LETTERS):
                raise ValueError(f"第 {i + 1} 组候选缺失")
        self.path = self.folder / "votes.json"
        if self.path.is_symlink():
            raise ValueError("投票文件不能是符号链接")
        self.results = {}
        if self.path.exists():
            saved = json.loads(self.path.read_text(encoding="utf8"))
            if saved["key"] != self.key:
                raise ValueError("投票与当前盲选包不符")
            for num, record in saved["results"].items():
                if str(int(num)) != num:
                    raise ValueError("照片序号错误")
                self.validate(int(num), record)
                self.results[num] = record

    def validate(self, index, record):
        if (
            not 0 <= index < len(self.frames)
            or record["choice"] not in (*LETTERS, PASS)
            or record["reason"] not in ("", *REASONS)
        ):
            raise ValueError("无效选择")

    def choose(self, index, choice, reason=""):
        record = dict(choice=choice, reason=reason)
        self.validate(index, record)
        updated = {**self.results, str(index): record}
        atomic(self.path, encoded(dict(key=self.key, results=updated)))
        self.results = updated

    def next_open(self):
        return next((i for i in range(len(self.frames)) if str(i) not in self.results), 0)

    @property
    def complete(self):
        return len(self.results) == len(self.frames)

    def report(self):
        if not self.complete:
            raise ValueError("完成全部评选后可揭晓")
        rows = []
        for i, frame in enumerate(self.frames):
            record = self.results[str(i)]
            choice = record["choice"]
            style = PASS if choice == PASS else frame["order"][LETTERS.index(choice)]
            rows.append(dict(series=frame["series"], scene=frame["scene"], style=style, **record))
        return rows

    def export(self, parent):
        rows = self.report()
        dest = Path(parent) / ("Vemo-picks-" + uid()[:10])
        dest.mkdir()
        try:
            for i, r in enumerate(rows):
                if r["choice"] != PASS:
                    shutil.copyfile(photo(self.folder, i, r["choice"]), dest / f"{i + 1:03d}.jpg")
            atomic(dest / "choices.json", encoded(rows))
        except BaseException:
            shutil.rmtree(dest, ignore_errors=True)
            raise
        return dest
