import json
from copy import deepcopy

import numpy as np
import pytest
from PIL import Image, ImageDraw

from vemo.bridge import Bridge
from vemo.creator import shooting_list
from vemo.develop import export_preset, import_preset, render, settings
from vemo.example import sample
from vemo.images import features, read
from vemo.output import IG, RED
from vemo.ranking import ranked
from vemo.store import Library
from vemo.studies import LESSONS, SHOTS, active, role, shot, study_recipe
from vemo.study_tools import (
    SCOPES,
    adopt,
    alternatives,
    apply_tone,
    cut,
    lesson_draft,
    review,
    substitute,
    worksheet,
)
from vemo.util import digest, fingerprint


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    folder = tmp_path_factory.mktemp("study")
    db = Library(folder / "资料库")
    pid = next(iter(db.projects()))
    db.scan(pid, sample(folder / "插画"))
    return db, pid


def test_all_lessons_distinct_and_reversible(library):
    db, pid = library
    state, photos = db.state(pid), db.photos(pid)
    before = deepcopy(state)
    orders = set()
    assert len(LESSONS) == 8
    for key, lesson in LESSONS.items():
        trial = cut(photos, state, key, 35, 6, SCOPES[0])
        assert len(set(trial["ids"])) == 6
        assert len(lesson.sequence.split()) == 6
        assert {role(lesson, i, 6)[1] for i in range(6)} == set(SHOTS)
        assert lesson.question in worksheet(photos, state, key, trial["ids"])
        orders.add(tuple(trial["ids"]))
        sc = next(iter(trial["scores"].values()))
        score = sc["study"]
        assert score["weight"] == 35 and len(score["points"]) == 4
        assert sc["total"] == pytest.approx(0.65 * score["base"] + 0.35 * score["score"], abs=0.051)
    assert len(orders) > 2
    assert state == before
    base = ranked(photos, state)
    assert cut(photos, state, "shape", 0, 6, SCOPES[0])["scores"] == base
    adopt(state, trial)
    assert active(state) == lesson and not state["edits"]
    state["study"] = {}
    assert ranked(photos, state) == base


def test_measurements():
    image = Image.new("RGB", (320, 260), "white")
    assert features(image)["visual"]["色相丰富"] == 0
    draw = ImageDraw.Draw(image)
    for i, c in enumerate(["red", "green", "blue", "yellow", "cyan"]):
        draw.rectangle((20 + i * 50, 20, 65 + i * 50, 225), c)
    values = features(image)["visual"]
    assert all(0 <= v <= 100 for v in values.values())
    assert values["明暗跨度"] > 40 and values["长线"] > 30 and values["色相丰富"] >= 80


def test_lock_swaps_and_shot_override(library):
    db, pid = library
    state, photos = db.state(pid), db.photos(pid)
    trial = cut(photos, state, "moment", 35, 6, SCOPES[0])
    orig = trial["ids"][0]
    choices = alternatives(photos, state, trial, 0)
    substitute(state, trial, 0, choices[0][0])
    assert not state["order"] and orig not in trial["ids"]
    adopt(state, trial)
    picked = state["order"][0]
    state["locks"] = [picked]
    state["ai"][picked] = {state["purpose"]: dict(shot="中景")}
    assert shot(state, picked) == ("中景", "AI")
    state["edits"][picked] = dict(shot="远景")
    assert shot(state, picked) == ("远景", "手工")
    assert shooting_list(state, photos)[0][-1] == 1
    assert "5 张未判定" in review(photos, state, "moment", state["order"])[0]
    assert not alternatives(photos, state, trial, 0)
    with pytest.raises(ValueError):
        substitute(state, trial, 0, orig)
    state["edits"][orig] = {"flag": "排除"}
    trial = cut(photos, state, "shape", 50, 6, SCOPES[0])
    assert trial["ids"][0] == picked and orig not in trial["ids"]
    assert cut(photos, state, "shape", 50, 6, SCOPES[2])["ids"] == state["order"]
    assert set(cut(photos, state, "shape", 50, 6, SCOPES[1])["ids"]) == set(state["order"])
    state["edits"][picked]["flag"] = "暂缓"
    with pytest.raises(ValueError, match="解锁"):
        cut(photos, state, "shape", 50, 6, SCOPES[0])


def test_tones_roundtrip_and_lightroom_queue(library, tmp_path):
    db, pid = library
    photo_id, photo = next(iter(db.photos(pid).items()))
    im = read(photo["path"], 320)
    q = Bridge(tmp_path / "队列")
    (q.root / "connection.json").write_text(json.dumps(dict(protocol=1, catalog="mock")))
    results = set()
    for key, lesson in LESSONS.items():
        rec = study_recipe(key)
        params = settings(rec, photo["f"])
        folder = export_preset(tmp_path, lesson.tone, params)
        assert import_preset(folder / "Vemo.xmp") == (params, [])
        job = q.enqueue(photo["path"], photo_id, params, digest(rec))
        assert q.details(job)["settings"] == params
        assert render(im, study_recipe(key, 0), photo["f"]).tobytes() == im.tobytes()
        processed = render(im, rec, photo["f"])
        results.add(processed.tobytes())
        if rec["params"].get("Saturation") == -100:
            for x in [
                np.asarray(processed),
                render(np.asarray(im, dtype="uint16") * 257, rec, photo["f"]),
            ]:
                assert np.array_equal(x[:, :, 0], x[:, :, 1])
                assert np.array_equal(x[:, :, 0], x[:, :, 2])
    assert len(results) == len(LESSONS)
    assert fingerprint(photo["path"]) == photo_id


def test_tone_protection_and_public_fields(library):
    db, pid = library
    state, photos = db.state(pid), db.photos(pid)
    adopt(state, cut(photos, state, "presence", 35, 6, SCOPES[0]))
    a, b, *_ = state["order"]
    state["edits"] = {a: dict(recipe=study_recipe("shape")), b: {"return": "external.tif"}}
    original = deepcopy(state["edits"])
    assert apply_tone(state, state["order"], "presence", 100) == 4
    assert state["edits"][a] == original[a] and state["edits"][b] == original[b]
    assert apply_tone(state, state["order"], "presence", 100, True) == 5
    assert state["edits"][b] == original[b]
    state["study_reviews"] = {"presence": {"private": "TEST_SECRET"}}
    for platform, field in [(IG, "故事"), (RED, "正文")]:
        draft = lesson_draft(state, platform, "先看窗边的高光", str)
        assert draft["fields"][field] == "先看窗边的高光" and field in draft["locks"]
        assert "TEST_SECRET" not in str(draft)
        assert draft["ids"] == state["order"]
        assert not draft.get("posted")
    with pytest.raises(ValueError):
        lesson_draft(state, RED, " ", str)


def test_legacy_measurement(tmp_path):
    source = tmp_path / "old"
    source.mkdir()
    im = source / "test.png"
    Image.new("RGB", (90, 100), "red").save(im)
    db = Library(tmp_path / "library")
    pid = next(iter(db.projects()))
    db.scan(pid, source)
    f = next(iter(db.photos(pid).values()))["f"]
    f.pop("visual")
    with db.connection() as con:
        con.execute("UPDATE assets SET features=?", (json.dumps(f),))
    im.rename(tmp_path / "moved.png")
    old = cut(db.photos(pid), db.state(pid), "moment", 35, 6, SCOPES[0])
    assert next(iter(old["scores"].values()))["study"]["weight"] < 35
    assert db.measure_visuals(pid) == (1, 0)
    assert db.measure_visuals(pid) == (0, 0)
    assert "visual" in next(iter(db.photos(pid).values()))["f"]


@pytest.mark.parametrize("flag", ["排除", "暂缓"])
def test_locks_consistent_for_every_selection(library, flag):
    from vemo.ranking import choose

    db, pid = library
    s, photos = db.state(pid), db.photos(pid)
    s["order"] = list(photos)[:6]
    pinned = s["order"][0]
    s["locks"] = [pinned]
    s["edits"][pinned] = {"flag": flag}
    before = deepcopy(s)
    with pytest.raises(ValueError, match="解锁"):
        choose(photos, s, 6)
    for scope in SCOPES:
        with pytest.raises(ValueError, match="解锁"):
            cut(photos, s, "moment", 35, 6, scope)
    assert before == s
    s["locks"] = []
    assert pinned not in choose(photos, s, 6)[0]


def test_lesson_respects_platform_subset_and_limit(library, monkeypatch, tmp_path):
    db, pid = library
    state = db.state(pid)
    adopt(state, cut(db.photos(pid), state, "moment", 35, 12, SCOPES[0]))
    original = deepcopy(state)
    order = state["order"]
    config = tmp_path / "limits.json"
    config.write_text('{"instagram_images": 3}')
    monkeypatch.setenv("VEMO_PLATFORM_CONFIG", str(config))
    with pytest.raises(ValueError, match="1 至 3"):
        lesson_draft(state, IG, "四张", str, ids=order[:4])
    assert len(lesson_draft(state, RED, "四张", str, ids=order[:4])["ids"]) == 4
    for ids in ([], ["missing"], [order[1], order[1]]):
        with pytest.raises(ValueError):
            lesson_draft(state, IG, "观察", str, ids=ids)
    selected = order[-3:]
    draft = lesson_draft(state, IG, "观察", str, ids=selected)
    assert draft["ids"] == selected and draft["versions"] == selected
    assert draft["study_key"] == "moment" and state == original
