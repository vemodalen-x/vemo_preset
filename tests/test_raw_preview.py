"""Test thumbnail orientation without depending on a particular camera or sample file."""

from contextlib import nullcontext
from io import BytesIO
from types import SimpleNamespace

import pytest
import rawpy
from PIL import Image, ImageDraw

from vemo.editing import Editing
from vemo.images import RAW_PREVIEW_VERSION, read
from vemo.store import Library, initial
from vemo.util import digest


def raw_preview(monkeypatch, orientation, flip, bitmap=False):
    # A plain rectangle cannot distinguish clockwise from counterclockwise.
    im = Image.new("RGB", (720, 480), "black")
    ImageDraw.Draw(im).rectangle((0, 0, 220, 152), fill="white")
    if bitmap:
        import numpy as np

        thumb = SimpleNamespace(format=rawpy.ThumbFormat.BITMAP, data=np.asarray(im))
    else:
        info = Image.Exif()
        if orientation is not None:
            info[274] = orientation
        stream = BytesIO()
        im.save(stream, "JPEG", exif=info)
        thumb = SimpleNamespace(format=rawpy.ThumbFormat.JPEG, data=stream.getvalue())
    raw = SimpleNamespace(extract_thumb=lambda: thumb, sizes=SimpleNamespace(flip=flip))
    monkeypatch.setattr(rawpy, "imread", lambda _: nullcontext(raw))
    return raw


@pytest.mark.parametrize(
    "orientation,flip,expected",
    [
        (8, 5, (60, 90, 5, 84)),
        (6, 6, (60, 90, 54, 5)),
        (6, 5, (60, 90, 54, 5)),
        (3, 3, (90, 60, 84, 54)),
        (2, 6, (90, 60, 84, 5)),
        (1, 5, (60, 90, 5, 84)),
        (None, 6, (60, 90, 54, 5)),
        (1, 0, (90, 60, 5, 5)),
    ],
)
def test_preview_turns_once(tmp_path, monkeypatch, orientation, flip, expected):
    raw_preview(monkeypatch, orientation, flip)
    path = tmp_path / "portrait.ARW"
    path.touch()
    im = read(path, 90)
    width, height, x, y = expected
    assert im.size == (width, height)
    assert im.getpixel((x, y))[0] > 230


def test_bitmap_uses_raw_rotation(tmp_path, monkeypatch):
    path = tmp_path / "untagged.NEF"
    path.touch()
    raw_preview(monkeypatch, None, 6, bitmap=True)
    im = read(path, 90)
    assert im.size == (60, 90)
    assert im.getpixel((54, 5))[0] > 230


def test_rescan_repairs_stale_raw_cache_once(tmp_path, monkeypatch):
    folder = tmp_path / "photos"
    folder.mkdir()
    path = folder / "portrait.ARW"
    path.touch()
    raw_preview(monkeypatch, 8, 5)
    monkeypatch.setattr("vemo.store.metadata", lambda _: {})
    db = Library(tmp_path / "library")
    project = next(iter(db.projects()))
    assert db.scan(project, folder) == (1, 0, 0, [])
    key, photo = next(iter(db.photos(project).items()))
    state = db.state(project)
    state.update(order=[key], locks=[key], edits={key: {"stars": 5}})
    db.save(project, state, "keep")
    with db.connection() as c:
        c.execute("UPDATE assets SET features=? WHERE id=?", ('{"ratio":1.5}', key))
    Image.new("RGB", (180, 120)).save(photo["thumb"])
    assert db.scan(project, folder) == (0, 1, 0, [])
    features = db.photos(project)[key]["f"]
    assert features["raw_preview"] == RAW_PREVIEW_VERSION and features["ratio"] < 1
    assert read(photo["thumb"]).size == (480, 720)
    assert db.state(project) == state

    monkeypatch.setattr("vemo.store.read", lambda *_: pytest.fail("unexpected re-decode"))
    assert db.scan(project, folder) == (0, 1, 0, [])


def test_repair_invalidates_developed_previews_only_for_affected_raws(tmp_path):
    state = initial()
    features = {}
    ctx = SimpleNamespace(
        pool=None,
        db=SimpleNamespace(thumbs=tmp_path),
        s=state,
        photos={"k": {"f": features}},
        edit=lambda k: state["edits"].get(k, {}),
    )
    inputs = ["k", None, None, None, state["recipe"]]
    original = tmp_path / (digest(inputs) + ".jpg")
    repaired = tmp_path / (digest([*inputs, RAW_PREVIEW_VERSION]) + ".jpg")
    original.touch()
    repaired.touch()
    assert Editing.preview_path(ctx, "k") == str(original)
    features["raw_preview"] = RAW_PREVIEW_VERSION
    assert Editing.preview_path(ctx, "k") == str(repaired)
    state["edits"]["k"] = {"return": "retouched.tif"}
    inputs[1] = "retouched.tif"
    external = tmp_path / (digest(inputs) + ".jpg")
    external.touch()
    assert Editing.preview_path(ctx, "k") == str(external)
