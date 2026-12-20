import json
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
import pytest
from PIL import Image
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from vemo import taste
from vemo.ballot_ui import BlindReview
from vemo.blind import BENCHMARK, PASS, Ballot, clean_jpeg, make_deck, photo
from vemo.develop import render
from vemo.fieldnotes import STUDIES, find_studies
from vemo.images import SRGB, features
from vemo.lab import PROFILE, VOTES, store_choices
from vemo.lookbook import build_index, filter_index
from vemo.store import Library
from vemo.ui import Main


def profile():
    samples = []
    for luma, delta in ((47, 18), (196, -8)):
        for i in range(14):
            samples.append(
                dict(x=[5, luma + i, 222, 2, -2, 24], delta=[0, delta, 0, 2, 2, 6, 17, 4, 4])
            )
    return dict(samples=samples, version=1, unreadable=0, matched=len(samples))


def rows(n=2):
    for _ in range(n):
        yield dict(
            series="test",
            scene="低光",
            images={
                k: Image.new("RGB", (600, 480), c)
                for k, c in zip(taste.SIDES, ["red", "green", "blue"])
            },
        )


def test_matching_by_exif_and_collision(tmp_path, monkeypatch):
    raw, jpg = tmp_path / "raw", tmp_path / "jpg"
    raw.mkdir()
    jpg.mkdir()
    for name in ["a", "b", "c", "d"]:
        (raw / (name + ".ARW")).touch()
        (jpg / (name + "-编辑.jpg")).touch()
    (raw / "second").mkdir()
    (raw / "second/a.ARW").touch()
    (jpg / "d.jpg").touch()

    def metadata(p):
        if p.name == "b-编辑.jpg":
            return None
        return taste.stem(p), "other" if p.name == "c.ARW" else "cam", "time"

    monkeypatch.setattr(taste, "capture", metadata)
    matches, stats = taste.match_pairs(jpg, raw)
    assert len(matches) == 1 and matches[0][0].stem == "d"
    assert stats == dict(ambiguous=1, repeat=1, mismatch=1, no_exif=1, matched=1, scanned=5)
    with pytest.raises(InterruptedError):
        taste.match_pairs(jpg, raw, cancel=lambda: True)


def test_exif_read_and_noncanonical_name(tmp_path):
    p = tmp_path / "IMG012_Edit.jpg"
    info = Image.Exif()
    info[272] = "Camera"
    info[34665] = {36867: "2025:01:01 10:00:00"}
    Image.new("RGB", (120, 80)).save(p, exif=info)
    assert taste.capture(p) == ("img012", "camera", "2025:01:01 10:00:00")
    assert taste.stem(Path("IMG012-extra.jpg")) == "img012-extra"


def test_nearest_scene_and_failure_cases():
    data = profile()
    assert taste.predict(data, [5, 50, 222, 2, -2, 24])["delta"][1] == 18
    assert taste.predict(data, [5, 198, 222, 2, -2, 24])["delta"][1] == -8
    with pytest.raises(ValueError):
        taste.predict({"version": 1, "samples": []}, [0] * 6)
    data["samples"][0]["delta"][2] = float("nan")
    with pytest.raises(ValueError):
        taste.predict(data, [0] * 6)


def test_learner_skips_failures_and_keeps_only_statistics(monkeypatch):
    def observe(path, *_):
        if path.endswith("0"):
            raise OSError()
        if path.endswith("1"):
            return None
        return profile()["samples"][0]

    monkeypatch.setattr(taste, "observe_pair", observe)
    pairs = [(f"private/{i}", f"secret/{i}") for i in range(7)]
    data = taste.learn(pairs)
    assert data["unreadable"] == 1 and len(data["samples"]) == 5
    assert "private" not in json.dumps(data) and "secret" not in json.dumps(data)
    with pytest.raises(InterruptedError):
        taste.learn(pairs, cancel=lambda: True)
    with pytest.raises(ValueError):
        taste.learn(pairs[:4])


def test_portrait_lift_feather_and_render_ranges():
    src = Image.new("RGB", (480, 384), (128, 118, 100))
    obs = taste.observations(src)[0]
    pred = taste.predict(profile(), obs)
    f = features(src)
    assert len({render(src, taste.recipe(pred, k), f).tobytes() for k in taste.SIDES}) == 3
    assert render(src, taste.recipe(pred, amount=0), f).tobytes() == src.tobytes()
    rec = taste.recipe(dict(pred, regions=[[0.5, 0.5, 0.35, 0.48]]))
    rec["params"]["GrainAmount"] = 0
    dst = np.asarray(render(src, rec, f))
    assert not np.array_equal(dst[192, 240], dst[0, 0])
    assert np.array_equal(dst[191, 240], dst[192, 240])
    assert render(np.asarray(src).astype(np.uint16) * 257, rec, f).dtype == np.uint16


def test_gallery_and_sources(tmp_path):
    photos = tmp_path / "photos"
    photos.mkdir()
    Image.new("RGB", (192, 320), (245, 240, 210)).save(photos / "warm.jpg")
    (photos / "bad.jpg").write_text("bad")
    index = build_index(photos)
    assert index["failures"] == 1
    assert len(filter_index(index, "warm", frame="竖幅", hue="偏暖", light="明亮")) == 1
    assert not filter_index(index, portrait=True)
    assert len({s.url for s in STUDIES}) == len(STUDIES) >= 40
    assert all(urlsplit(s.url).scheme == "https" and s.action for s in STUDIES)
    for source in ["摄影笔记", "500px", "Unsplash", "马格南", "Vogue", "酒井貴弘", "夏永康"]:
        assert find_studies(query=source)


def test_jpeg_metadata_removed_without_reencoding(tmp_path):
    p = tmp_path / "private.jpg"
    exif = Image.Exif()
    exif[315] = "Owner"
    Image.new("RGB", (120, 80), "pink").save(p, exif=exif, xmp=b"private-marker", icc_profile=SRGB)
    payload = clean_jpeg(p)
    with Image.open(BytesIO(payload)) as cleaned, Image.open(p) as src:
        assert cleaned.tobytes() == src.tobytes()
        assert cleaned.info["icc_profile"] == SRGB and not cleaned.getexif()
        assert b"private-marker" not in payload and b"Owner" not in payload
    p.write_bytes(payload[:500])
    with pytest.raises(ValueError):
        clean_jpeg(p)


def test_blind_package_reopen_revote_and_export(tmp_path):
    folder = make_deck(tmp_path, rows())
    b = Ballot(folder)
    assert not b.complete and b.next_open() == 0
    with pytest.raises(ValueError):
        b.report()
    for frame in b.frames:
        assert set(frame["order"]) == set(taste.SIDES)
    b.choose(0, "A", "肤色")
    b = Ballot(folder)
    assert b.next_open() == 1
    b.choose(0, "B")
    b.choose(1, PASS)
    assert b.complete and b.report()[0]["style"] == b.frames[0]["order"][1]
    dest = b.export(tmp_path)
    assert (dest / "001.jpg").read_bytes() == photo(folder, 0, "B").read_bytes()
    assert not (dest / "002.jpg").exists()
    db = Library(tmp_path / "lib")
    store_choices(db, b.key, b.report())
    b.choose(0, "C")
    store_choices(db, b.key, b.report())
    votes = db.cache(VOTES)[b.key]
    assert len(votes) == 2 and taste.recommended(votes, "低光") == b.frames[0]["order"][2]
    assert taste.recommended(votes, "明亮") == "个人"
    with pytest.raises(ValueError):
        b.choose(-1, "A")
    with pytest.raises(ValueError):
        photo(folder, 1, "../")
    photo(folder, 1, "A").unlink()
    with pytest.raises(ValueError):
        Ballot(folder)


def test_deck_cancel_and_corrupt_progress(tmp_path):
    with pytest.raises(InterruptedError):
        make_deck(tmp_path, rows(), lambda: True)
    assert not list(tmp_path.iterdir())
    folder = make_deck(tmp_path, rows())
    b = Ballot(folder)
    b.path.write_text(json.dumps(dict(key="other", results={})))
    with pytest.raises(ValueError):
        Ballot(folder)


def test_desktop_review_and_non_destructive_apply(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    b = Ballot(make_deck(tmp_path, rows()))
    d = BlindReview(None, b)
    d.show()
    app.processEvents()
    assert not d.results.isEnabled() and all(p.pixmap().width() > 1 for p in d.pictures)
    d.toggle(1)
    d.vote("C")
    assert not b.results
    d.vote("B")
    assert d.index == 1 and d.solo is None
    d.vote(PASS)
    assert d.results.isEnabled()
    assert all(s not in d.status.text() for s in taste.SIDES)
    d.close()
    w = Main(tmp_path / "db", QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat))
    w.db.cache(PROFILE, profile())
    w.imported(w.db.scan(w.pid, b.folder / "photos"))
    w.go(1)
    k = w.current
    monkeypatch.setattr(w, "run", lambda title, task, done: done(task(lambda *a: None, lambda: False)))
    w.personalize([k], profile(), "个人", 70, [])
    assert w.edit(k)["recipe"]["learned"]["style"] == "个人"
    w.undo()
    assert "recipe" not in w.edit(k)
    ids = list(w.photos)[:2]
    expected = {w.photos[pid]["path"]: [[0.2 + i * 0.5, 0.5, 0.3, 0.4]] for i, pid in enumerate(ids)}

    def predict(data, path, model, regions=None):
        return dict(delta=[0] * 9, scene="日常", regions=expected[path] if regions is None else regions)

    monkeypatch.setattr("vemo.lab.predict_photo", predict)
    w.apply_personal_group(ids, dict(learned={"style": "画报"}, amount=54, protect=False))
    for pid in ids:
        r = w.edit(pid)["recipe"]
        assert r["learned"]["regions"] == expected[w.photos[pid]["path"]]
        assert r["amount"] == 54 and not r["protect"]
    manual = [[0.3, 0.4, 0.12, 0.17]]
    w.set_face_regions(k, manual, [])
    w.personalize(ids, profile(), "封面", 70, [])
    assert w.edit(k)["recipe"]["learned"]["regions"] == manual
    w.set_face_regions(k, [], manual)
    assert w.predict_for(k, profile(), None)["regions"] == []
    w.set_face_regions(k, None, manual)
    assert "face_regions" not in w.edit(k)
    assert w.edit(k)["recipe"]["learned"]["regions"] == manual
    w.close()


def test_benchmark_is_separate_and_ties_favor_personal(tmp_path, monkeypatch):
    entry = next(rows(1))
    entry["images"] = dict(zip(BENCHMARK, entry["images"].values()))
    folder = make_deck(tmp_path, [entry], benchmark=True)
    b = Ballot(folder)
    b.choose(0, "A")
    assert b.benchmark and b.report()[0]["style"] in BENCHMARK
    db = Library(tmp_path / "lib")
    app = QApplication.instance() or QApplication([])

    def verify(dialog):
        assert dialog.on_reveal is None
        return 0

    monkeypatch.setattr(BlindReview, "exec", verify)
    from vemo.lab import open_ballot

    assert open_ballot(None, folder, db) == 0
    app.processEvents()
    assert not db.cache(VOTES)
    votes = [dict(scene="明亮", style=style) for style in ("画报", "封面")]
    assert taste.recommended(votes, "明亮") == "个人"


def test_manual_face_drag_and_auto_restore():
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtTest import QTest

    from vemo.regions import FaceDialog, face_box

    assert face_box(QPointF(60, 40), QPointF(-10, -2), QRectF(0, 0, 120, 80)) == [0.25, 0.25, 0.5, 0.5]
    assert face_box(QPointF(0, 0), QPointF(1, 5), QRectF(0, 0, 120, 80)) is None
    app = QApplication.instance() or QApplication([])
    d = FaceDialog(None, Image.new("RGB", (480, 640)), [[0.6, 0.3, 0.2, 0.2]], None)
    d.show()
    app.processEvents()
    v = d.view
    v.fit()
    assert v.override is None and len(v.rings) == 1
    v.scale(1.3, 1.3)
    start = v.mapFromScene(QPointF(120, 160))
    end = v.mapFromScene(QPointF(240, 320))
    QTest.mousePress(v.viewport(), Qt.LeftButton, pos=start)
    QTest.mouseMove(v.viewport(), end)
    QTest.mouseRelease(v.viewport(), Qt.LeftButton, pos=end)
    assert np.allclose(v.override, [[0.375, 0.375, 0.25, 0.25]], atol=0.008)
    v.select([])
    assert v.override == [] and len(v.rings) == 0
    v.select(None)
    assert v.override is None and len(v.rings) == 1
    d.close()
