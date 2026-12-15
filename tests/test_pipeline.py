import os
import shutil
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from vemo.develop import (
    STYLES,
    accept_tiff,
    export_preset,
    import_preset,
    render,
    retouch,
    save_tiff,
    settings,
)
from vemo.example import sample
from vemo.images import SRGB, features, grid, read
from vemo.output import IG, RED, captions, export
from vemo.ranking import choose, ranked
from vemo.store import Library
from vemo.util import fingerprint


@pytest.fixture
def library(tmp_path):
    root = sample(tmp_path / "例子")
    db = Library(tmp_path / "library")
    return root, db, next(iter(db.projects()))


def test_workflow(library, tmp_path):
    root, db, pid = library
    orig = next(root.rglob("*.jpg"))
    shutil.copyfile(orig, root / "重复.jpg")
    (root / "损坏.jpg").write_bytes(b"wrong")
    (root / "保留.xmp").write_text("keep")
    before = {p: fingerprint(p) for p in root.rglob("*") if p.is_file()}
    with pytest.raises(InterruptedError):
        db.scan(pid, root, cancel=lambda: len(db.photos(pid)) >= 4)
    assert len(db.photos(pid)) == 4
    assert db.scan(pid, root)[0] == 26
    added, dup, pair, errors = db.scan(pid, root)
    assert added == 0 and dup == 31 and len(errors) == 1
    photos = db.photos(pid)
    assert len(photos) == 30 and len({p["scene"] for p in photos.values()}) >= 3
    s = db.state(pid)
    rank = ranked(photos, s)
    assert list(rank) != list(ranked(photos, s, "小红书封面"))
    s["order"], s["why"] = choose(photos, s)
    assert len(set(s["order"])) == 9
    s["locks"] = [s["order"][1], s["order"][6]]
    s["purpose"] = "小红书封面"
    order, _ = choose(photos, s)
    assert [order[i] for i in (1, 6)] == s["locks"]
    with pytest.raises(ValueError):
        export(tmp_path, photos, s, order)
    db.save(pid, s, "选择")
    s["edits"] = {k: dict(rights=True, alt="<测试>") for k in order}
    s["critique"] = {order[0]: {"watch": "未公开评语"}}
    s["brand"] = {"系列": "<script>", "公开联系": "示例"}
    rev = db.save(pid, s, "授权")
    assert db.restore(pid) and not db.state(pid)["edits"]
    db.restore(pid, rev)
    assert Library(db.root).state(pid) == s
    folder, files = export(tmp_path, photos, s, order)
    page = (folder / "index.html").read_text(encoding="utf8")
    assert "<script>" not in page and "&lt;测试&gt;" in page and 'src="01.jpg"' in page
    assert "未公开评语" not in page
    assert (folder / "contact.jpg").exists()
    for f in files:
        im = Image.open(f)
        assert not im.getexif() and im.info["icc_profile"] == SRGB
    for platform in [IG, RED]:
        cp = captions(platform, "复古港风", {}, 6)
        assert ("开头" in cp) == (platform == RED)
        folder, files = export(tmp_path, photos, s, order[:6], platform, cp)
        assert len(files) == 6 and (folder / "文案.txt").exists()
        assert all("未公开评语" not in p.read_text(encoding="utf8") for p in folder.glob("*.txt"))
    assert all(fingerprint(p) == sha for p, sha in before.items())
    assert Library(db.backup(tmp_path)).state(pid) == s


def test_reference():
    im = Image.new("RGB", (300, 300))
    for i in range(9):
        x, y = i % 3 * 100, i // 3 * 100
        im.paste((20 * i, 90, 100), (x, y, x + 100, y + 100))
    assert len(grid(im)) == 9
    assert [r["index"] for r in grid(im, 2, 2, (30, 0, 240, 250), [2])] == [1, 3, 4]


def test_recipes(library, tmp_path):
    root, _, _ = library
    im = read(next(root.rglob("*.jpg")))
    f = features(im)
    assert len({render(im, dict(name=name, amount=100), f).tobytes() for name in STYLES}) == 3
    assert render(im, dict(name="小清新", amount=0), f).tobytes() == im.tobytes()
    adjusted = retouch(im, [(0.5, 0.5, 0.3, True), (0.5, 0.5, 0.1, False)], 80)
    bbox = ImageChops.difference(im, adjusted).getbbox()
    assert bbox and bbox[0] > 0 and bbox[1] > 0 and bbox[2] < im.width
    assert adjusted.getpixel((im.width // 2, im.height // 2)) == im.getpixel(
        (im.width // 2, im.height // 2)
    )
    params = settings(dict(name="小清新", amount=75), f)
    dest = export_preset(tmp_path, "小清新", params)
    assert import_preset(dest / "Vemo.xmp") == (params, [])
    save_tiff(im, tmp_path / "a.tif")
    accept_tiff(tmp_path / "a.tif", im.size)
    with pytest.raises(ValueError):
        accept_tiff(tmp_path / "a.tif", (1, 2))


@pytest.mark.skipif(not os.getenv("VEMO_RAW_DIR"), reason="Set VEMO_RAW_DIR to rawpy test directory")
@pytest.mark.parametrize("file", ["RAW_CANON_40D_SRAW_V103.CR2", "iss030e122639.NEF"])
def test_raw(tmp_path, file):
    folder = tmp_path / "原片"
    folder.mkdir()
    path = folder / file
    shutil.copyfile(Path(os.environ["VEMO_RAW_DIR"]) / file, path)
    path.with_suffix(".xmp").write_bytes(b"never modify")
    original = fingerprint(path)
    read(path, 960).save(path.with_suffix(".jpg"))
    db = Library(tmp_path / "db")
    pid = next(iter(db.projects()))
    assert db.scan(pid, folder) == (1, 0, 1, [])
    assert db.photos(pid)[original]["meta"]["机型"]
    assert read(path).width >= 1900
    import tifffile

    from vemo.develop import send_tiff

    dest = tmp_path / "send.tif"
    size, bits = send_tiff(db.photos(pid)[original], original, db.state(pid), dest)
    from vemo.images import SRGB_HASH

    accept_tiff(dest, size, SRGB_HASH, bits)
    with tifffile.TiffFile(dest) as f:
        assert f.pages[0].bitspersample == bits == 16
    assert fingerprint(path) == original and path.with_suffix(".xmp").read_bytes() == b"never modify"


def test_burst_scene_and_relocate(tmp_path):
    source = tmp_path / "原片"
    source.mkdir()
    for i in range(3):
        exif = Image.Exif()
        exif[34665] = {36867: f"2025:01:17 13:20:0{i}"}
        im = Image.new("RGB", (190, 130), (33 + i, 121, 135))
        from PIL import ImageDraw

        ImageDraw.Draw(im).rectangle((10 + i * 13, 15, 80, 74), fill=(230, 185, 140))
        im.save(source / f"img{i}.jpg", exif=exif)
    db = Library(tmp_path / "lib")
    pid = next(iter(db.projects()))
    assert db.scan(pid, source)[0] == 3
    assert sum(a["meta"].get("连拍") == "是" for a in db.photos(pid).values()) == 2
    moved = source.rename(tmp_path / "新位置")
    assert db.scan(pid, moved)[0] == 0
    photos = db.photos(pid)
    assert all(Path(p["path"]).parent == moved for p in photos.values())
    s = db.state(pid)
    ids = list(photos)
    s["edits"][ids[0]] = {"flag": "排除"}
    s["edits"][ids[1]] = {"flag": "暂缓"}
    assert choose(photos, s, 9)[0] == [ids[2]]


def test_copy_versions_after_backup(tmp_path):
    db = Library(tmp_path / "db")
    pid = next(iter(db.projects()))
    state = db.state(pid)
    version = db.root / "versions" / "retouch.jpg"
    Image.new("RGB", (120, 80)).save(version)
    state["edits"] = {"test": {"return": str(version)}}
    db.save(pid, state, "example")
    dest = db.backup(tmp_path)
    copy = Library(dest)
    assert Path(copy.state(pid)["edits"]["test"]["return"]).parent == dest / "versions"
    assert (dest / "VemoBackup.txt").exists()


def test_tiff_after_restart_and_legacy_profiles(tmp_path):
    import subprocess
    import sys
    from struct import pack

    from vemo.images import SRGB_HASH

    photo = Image.new("RGB", (28, 35), "ivory")
    new = tmp_path / "送修.tif"
    save_tiff(photo, new)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys;from vemo.develop import accept_tiff;from vemo.images import SRGB_HASH;"
            "assert SRGB_HASH==sys.argv[2];accept_tiff(sys.argv[1],(28,35),sys.argv[2],8)",
            str(new),
            SRGB_HASH,
        ],
        check=True,
    )
    legacy = SRGB[:24] + pack(">6H", 2024, 12, 31, 23, 59, 59) + SRGB[36:]
    old = tmp_path / "2.1.tif"
    photo.save(old, icc_profile=legacy)
    accept_tiff(old, photo.size)
    with pytest.raises(ValueError, match="sRGB"):
        accept_tiff(old, photo.size, SRGB_HASH)
    with pytest.raises(ValueError, match="色深"):
        accept_tiff(new, photo.size, SRGB_HASH, 16)
    for icc in (legacy[:-1] + bytes([legacy[-1] ^ 1]), b""):
        bad = tmp_path / "bad.tif"
        photo.save(bad, icc_profile=icc)
        with pytest.raises(ValueError, match="sRGB"):
            accept_tiff(bad, photo.size)
