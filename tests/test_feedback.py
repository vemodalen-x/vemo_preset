import json

import numpy as np
import pytest
from PIL import Image

from vemo.blind import PASS, Ballot, make_deck
from vemo.develop import render
from vemo.feedback import (
    eligible,
    finish_recipe,
    observed_shifts,
    shape_light,
    signature,
    theme_name,
    valid_signatures,
)
from vemo.lab import VOTES, store_choices
from vemo.store import Library
from vemo.taste import SIDES, recipe, recommended

TONES = dict(
    zip(SIDES, ([12, 100, 214, 166, 9, 12], [10, 90, 210, 160, 14, 15], [17, 124, 225, 185, 8, 8]))
)
SCENE = "日常"


def vote(theme="复古港风", style="封面"):
    return dict(style=style, scene=SCENE, reason="", theme=theme, tones=TONES)


def test_series_isolated_even_with_same_brightness():
    votes = [vote()] * 4 + [vote("小清新", "个人")] * 2 + [vote("小清新", PASS)] + [vote("", "画报")]
    assert recommended(eligible(votes, "日系  /  室外"), SCENE) == "个人"
    assert recommended(eligible(votes, "复古港风"), SCENE) == "封面"
    assert recommended(eligible(votes, "夜景"), SCENE) == "画报"
    assert not eligible(votes[:-1], "夜景")
    assert theme_name("试片") == ""
    assert theme_name("儿童写真") == "儿童写真"
    assert recommended(eligible(votes, "小清新"), "低光") == "个人"


def test_paired_feedback_limits_and_missing_data():
    assert observed_shifts([vote(), vote(), vote(style=PASS)]) == [0] * 6
    assert observed_shifts([vote()] * 3) == [1.5, 3.38, 2.25, 3.75, -1.31, -1.5]
    clipped = [vote()] * 12
    clipped[0] = dict(vote(), tones=dict(TONES, 封面=[0, 0, 0]))
    assert observed_shifts(clipped)[1] < 9
    assert not valid_signatures(dict(TONES, 封面=[0, 254, 100]))
    assert not valid_signatures(dict(TONES, 个人=[-2, 10, float("nan")]))
    assert not valid_signatures(dict(TONES, 画报=["bad"]))
    no_face = dict(vote(), tones={k: v[:3] for k, v in TONES.items()})
    assert observed_shifts([no_face] * 4)[3:] == [0, 0, 0]


def test_new_ballot_stores_paired_features_but_never_exports_them(tmp_path):
    images = {s: Image.new("RGB", (200, 300), c) for s, c in zip(SIDES, ("plum", "lavender", "orange"))}
    tones = {s: signature(im, [[0.6, 0.4, 0.35, 0.4]]) for s, im in images.items()}
    assert valid_signatures(tones)
    assert len(signature(images["个人"], [])) == 3
    b = Ballot(
        make_deck(tmp_path, [dict(series="港风 / 大堂", scene=SCENE, images=images, tones=tones)])
    )
    db = Library(tmp_path / "db")
    b.choose(0, "A")
    store_choices(db, b.key, b.report(), b.frames)
    assert db.cache(VOTES)[b.key][0]["theme"] == "复古港风"
    b.choose(0, "B")
    store_choices(db, b.key, b.report())
    assert db.cache(VOTES)[b.key][0]["tones"] == tones
    assert len(db.cache(VOTES)[b.key]) == 1
    assert "tones" not in json.loads((b.export(tmp_path) / "choices.json").read_text())[0]


def test_depth_toggle_and_film_curve():
    pred = dict(delta=[0, 10, 20, 1, 2, 3, 4, 5, 6], scene=SCENE, regions=[])
    assert finish_recipe(pred, "个人", 75, 0, []) == recipe(pred, "个人", 75)
    with pytest.raises(ValueError):
        finish_recipe(pred, "个人", 60, 101, [])
    result = finish_recipe(pred, "按盲选偏好", 75, 70, [vote()] * 4)
    pref = result["learned"]
    assert pref["style"] == "封面" and pref["tone"]["shifts"][1] > 0
    assert not any(finish_recipe(pred, "封面", 60, 100, [vote()] * 4)["learned"]["tone"]["shifts"])
    x = np.repeat(np.arange(256, dtype=np.float32)[None, :, None], 3, axis=2)
    y = shape_light(x, x.copy(), x[:, :, :1] / 255, dict(depth=100, shifts=[0] * 6), 1)
    assert y[0, 0, 0] == 0 and y[0, 255, 0] == 255
    assert np.diff(y[0, :, 0]).min() > 0
    assert y[0, 175, 0] - y[0, 65, 0] > 110
    assert y[0, 248, 0] - y[0, 242, 0] > 2
    y16 = render(np.repeat(x.astype("uint16") * 257, 400, axis=0), result, {"rgb": [127] * 3})
    assert y16.dtype == np.uint16 and y16.shape == (400, 256, 3)
    assert np.isfinite(y16).all()


def test_depth_preserves_endpoints_without_blocking_unclipped_channels():
    x = np.array([[[0, 0, 0], [0, 12, 83], [255, 255, 255]]], np.float32)
    outside = x + 12
    outside[:, 0] = x[:, 0] - 12
    y = shape_light(x, outside, x.mean(axis=2, keepdims=True) / 255, dict(depth=100, shifts=[0] * 6), 1)
    assert np.allclose(y[:, ::2], x[:, ::2])
    assert y[0, 1, 0] > 0
    assert y.min() >= 0 and y.max() <= 255


def test_layering_never_undoes_existing_highlight_or_shadow_recovery():
    source = np.array([[[0, 1, 2], [5, 7, 9], [249, 247, 246], [255, 255, 255]]], dtype=np.float32)
    recovered = source.copy()
    recovered[:, :2] += 11
    recovered[:, 2:] -= 13
    t = dict(depth=100, shifts=[-4, 9, 6, 0, 0, 0])
    out = shape_light(source, recovered, source.mean(axis=2, keepdims=True) / 255, t, 1)
    assert np.all(out[:, 2:] <= recovered[:, 2:] + 1e-4)
    assert np.all(out[:, :2] >= recovered[:, :2] - 1e-4)
    assert np.allclose(out, recovered)
