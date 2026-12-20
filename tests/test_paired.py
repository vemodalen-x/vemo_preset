from copy import deepcopy

import numpy as np
import pytest
from PIL import Image

from vemo.blind import BENCHMARK, LETTERS, PASS, Ballot, make_deck
from vemo.develop import render
from vemo.feedback import eligible, finish_recipe
from vemo.lab import VOTES, store_choices
from vemo.lighting import (
    balance_light,
    exposure_plan,
    face_mask,
    finish_light,
    light_proxy,
    luminance_guide,
)
from vemo.paired import PAIRS, combine, is_linked, link_reviews, update_benchmark
from vemo.store import Library
from vemo.taste import SIDES

NEUTRAL = [10, 100, 220, 165, 12, 8]
CONTROL = dict(zip(BENCHMARK, ([10, 120, 221, 150, 10, 10], NEUTRAL, NEUTRAL)))
PRED = dict(delta=[0] * 9, scene="日常", regions=[[0.5, 0.5, 0.25, 0.3]])
AUTO = "按盲选偏好"


def deck(tmp_path, series, second=False):
    labels = BENCHMARK if second else SIDES
    images = {s: Image.new("RGB", (32, 40), c) for s, c in zip(labels, ("red", "green", "blue"))}
    ballot = Ballot(
        make_deck(
            tmp_path,
            [
                dict(series=s, scene="日常", images=images, tones=dict.fromkeys(labels, NEUTRAL))
                for s in series
            ],
            benchmark=second,
        )
    )
    for i, frame in enumerate(ballot.frames):
        ballot.choose(i, LETTERS[frame["order"].index(labels[0])])
    return ballot


def test_explicit_indices_skip_back_and_do_not_double_count(tmp_path):
    db = Library(tmp_path / "db")
    a = deck(tmp_path, ["日系", "日系", "港风"])
    b = deck(tmp_path, ["港风", "日系"], True)
    store_choices(db, a.key, a.report(), a.frames)
    before = db.cache(VOTES)
    assert not is_linked(db, b.key)
    update_benchmark(db, b.key, b.report())
    assert not db.cache(PAIRS)
    for bad in [
        [(0, 0, CONTROL)],
        [(1, 1, CONTROL)] * 2,
        [(0, 1, CONTROL), (1, 1, CONTROL)],
        [(2, -1, CONTROL)],
        [(2, 0, dict(CONTROL, 前版=[10, 5, 8]))],
        [(0, 1, None)],
        [],
    ]:
        with pytest.raises(ValueError):
            link_reviews(db, a, b, bad)
    link_reviews(db, a, b, [(2, 0, CONTROL), (0, 1, CONTROL)])
    assert is_linked(db, b.key)
    votes = combine(before, db.cache(PAIRS))
    assert len(votes) == 3 and "control" not in votes[1]
    assert votes[0]["contrast"][1] == 20 and votes[2]["change"][3] == -15
    assert len(eligible(votes, "小清新")) == 2
    with pytest.raises(ValueError):
        update_benchmark(db, b.key, b.report()[::-1])
    b.choose(0, PASS)
    update_benchmark(db, b.key, b.report())
    assert db.cache(VOTES) == before
    assert "control" not in combine(before, db.cache(PAIRS))[2]
    a.choose(0, PASS)
    store_choices(db, a.key, a.report(), a.frames)
    assert all("control" not in v for v in combine(db.cache(VOTES), db.cache(PAIRS)))


def test_minimum_evidence_local_scene_and_direction_stability():
    row = dict(
        style="个人",
        theme="小清新",
        scene="日常",
        control="本人手修",
        contrast=[0, 20, 0],
        change=[0, 10, 0, -20, 0, 0],
    )
    votes = [row] * 3 + [dict(row, scene="明亮", contrast=[0, -10, 0], change=[0, 0, 0, 8])] * 6
    before = deepcopy(votes)
    for group in ([], votes[:2], [dict(row, style=PASS)] * 4):
        assert finish_recipe(PRED, AUTO, 75, 70, group, paired=True) == finish_recipe(
            PRED, AUTO, 75, 70, group
        )
    assert finish_recipe(PRED, "封面", 75, 70, votes, paired=True) == finish_recipe(
        PRED, "封面", 75, 70, votes
    )
    assert finish_recipe(PRED, AUTO, 75, 0, votes, paired=True) == finish_recipe(
        PRED, AUTO, 75, 0, votes
    )
    learned = finish_recipe(PRED, AUTO, 75, 70, votes, paired=True)["learned"]
    assert learned["style"] == "个人"
    shifts = learned["tone"]["shifts"]
    assert 0 < shifts[1] < 12 and -14 < shifts[3] < 0
    fallback = finish_recipe(dict(PRED, scene="低光"), AUTO, 75, 70, votes, paired=True)
    assert fallback["learned"]["tone"]["shifts"][1] < 0
    assert votes == before


def test_light_preserves_neutrals_and_separates_skin():
    gray = np.repeat(np.arange(256, dtype=np.float32)[None, :, None], 3, axis=2)
    ref = luminance_guide(light_proxy(Image.fromarray(gray.astype("uint8"))))

    def develop(skin=0, **kwargs):
        r = finish_recipe(PRED, AUTO, 100, 70, [], **kwargs)
        return finish_light(gray, gray.copy(), r, ref, 0, 256, 1, skin)

    film = develop(cinema=100)
    assert film[0, 65, 2] > film[0, 65, 0]
    assert np.array_equal(film[:, 229:], gray[:, 229:])
    assert np.abs(develop(1, cinema=100) - gray).max() < np.abs(film - gray).max() * 0.15
    clear = develop(clarity=100)
    assert clear[0, 76, 1] < 76 and clear[0, 165, 1] > 165
    assert np.min(np.diff(clear, axis=1)) > 0
    for out in (clear, film):
        assert np.array_equal(out[:, [0, 255]], gray[:, [0, 255]])
    for kw in [dict(clarity=-1), dict(cinema=101)]:
        with pytest.raises(ValueError):
            finish_recipe(PRED, AUTO, 75, 70, [], **kw)


def test_full_frame_guide_matches_stripes_and_disabled_is_identical():
    pixels = np.repeat(np.arange(256, dtype=np.uint16)[None, :, None] * 257, 3, axis=2)
    high = np.repeat(pixels, 871, axis=0)
    f = dict(rgb=[124] * 3)
    legacy = render(high, finish_recipe(PRED, AUTO, 75, 70, []), f)
    off = finish_recipe(PRED, AUTO, 75, 70, [], paired=True, clarity=0, cinema=0)
    assert np.array_equal(legacy, render(high, off, f))
    both = finish_recipe(PRED, AUTO, 75, 70, [], clarity=55, cinema=60)
    out = render(high, both, f)
    assert out.dtype == np.uint16 and not np.array_equal(legacy, out)
    guide = luminance_guide(light_proxy(high))
    assert max(guide.shape) == 850

    def stripe(y, n):
        x = high[y : y + n].astype(np.float32) / 257
        skin = face_mask(PRED["regions"], 256, len(high), y, len(x))
        return finish_light(x, x.copy(), both, guide, y, 256, len(high), skin)

    parts = np.concatenate([stripe(y, 192) for y in range(0, len(high), 192)])
    assert np.allclose(parts, stripe(0, len(high)), atol=1e-4)


def test_aggregate_anchors_use_real_face_evidence_and_protect_the_ends():
    row = dict(
        style="个人",
        theme="小清新",
        scene="日常",
        control="本人手修",
        selected=[12, 144, 215, 165, 9, 10],
    )
    no_face = dict(row, selected=row["selected"][:3])
    weak = finish_recipe(PRED, AUTO, 75, 70, [row, row, no_face], paired=True)
    assert weak["learned"]["targets"] == [144, 215]
    result = finish_recipe(PRED, AUTO, 75, 70, [row, row, row, no_face], paired=True)
    assert result["learned"]["targets"] == [144, 215, 165, 9, 10]
    plane = np.full((431, 260, 3), 65, np.float32)
    plan = exposure_plan(plane, result)
    assert plan[1] > plan[0] > 1

    def apply(start, stop):
        mask = face_mask(PRED["regions"], 260, 431, start, stop - start, broad=True)
        return balance_light(plane[start:stop], plan, mask)

    out = apply(0, 431)
    assert out[215, 130].mean() > out[215, 5].mean() > 65
    assert out[300, 130].mean() > out[130, 130].mean()
    assert np.allclose(out, np.concatenate([apply(0, 192), apply(192, 431)]))
    result["protect"] = False
    plan = exposure_plan(plane, result)
    assert plan[0] == plan[1] and not plan[2].any()
    x = np.repeat(np.arange(256, dtype=np.float32)[None, :, None], 3, axis=2)
    y = balance_light(x, plan, 0)
    assert y.min() == 0 and y.max() == pytest.approx(255, abs=1e-4) and np.diff(y, axis=1).min() > 0
    high = np.repeat(x.astype(np.uint16) * 257, 395, axis=0)
    raw = render(high, weak, dict(rgb=[120] * 3))
    assert raw.dtype == np.uint16 and raw.shape == high.shape
