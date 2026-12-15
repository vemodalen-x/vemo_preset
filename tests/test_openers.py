from copy import deepcopy

import pytest
from PIL import Image

from vemo.images import features
from vemo.ranking import choose, ranked
from vemo.store import initial
from vemo.studies import LESSONS
from vemo.studio import sequence_notes


@pytest.fixture
def candidates():
    base = features(Image.new("RGB", (90, 60), "gray"))
    photos = {
        "wide": dict(f=dict(base, ratio=1.85, top=0, comp=90), scene="corridor"),
        "tall": dict(f=dict(base, ratio=0.75, top=1, comp=85), scene="stairs"),
    }
    state = initial()
    state["weights"]["个人作品集"] = [0, 100, 0, 0, 0]
    state["weights"]["小红书封面"] = [0, 0, 0, 0, 100]
    return photos, state


def test_portfolio_uses_its_own_weights_even_for_the_first_frame(candidates):
    photos, state = candidates
    del state["openers"]  # pre-review projects
    order, reasons = choose(photos, state, 9)
    assert order == ["wide", "tall"]
    assert reasons["tall"].startswith("收尾")
    state["purpose"] = "小红书封面"
    assert choose(photos, state, 1)[0] == ["tall"]


def test_opener_per_purpose_leaves_scores_unchanged(candidates):
    photos, state = candidates
    before = ranked(photos, state)
    state["openers"] = {"个人作品集": "tall", "小红书封面": "wide"}
    state["critique"] = {"tall": {"keep": "私人观察"}}
    original = deepcopy(state)
    order, reasons = choose(photos, state)
    assert order == ["tall", "wide"]
    assert reasons["tall"] == "手选首图 · 个人作品集"
    assert state == original and ranked(photos, state) == before
    assert choose(photos, state, 0) == ([], {})
    state["purpose"] = "小红书封面"
    assert choose(photos, state, 1)[0] == ["wide"]


@pytest.mark.parametrize("flag", ["排除", "暂缓"])
def test_unavailable_opener_falls_back_to_eligible_photo(candidates, flag):
    photos, state = candidates
    state["openers"] = {"个人作品集": "tall"}
    state["edits"]["tall"] = {"flag": flag}
    assert choose(photos, state)[0] == ["wide"]
    state["edits"].clear()
    del photos["tall"]
    assert choose(photos, state)[0] == ["wide"]


@pytest.mark.parametrize("locked", ["wide", "tall"])
def test_manual_preference_never_moves_or_reuses_a_locked_photo(candidates, locked):
    photos, state = candidates
    state.update(order=["wide", "tall"], locks=[locked], openers={"个人作品集": "tall"})
    assert choose(photos, state)[0] == ["wide", "tall"]


def test_workshop_keeps_its_sequence(candidates):
    photos, state = candidates
    state["study"] = {"key": next(iter(LESSONS))}
    expected = choose(photos, state)
    state["openers"] = {"个人作品集": expected[0][1]}
    assert choose(photos, state) == expected


def test_sequence_reports_runs_once_and_treats_unknown_shots_as_gaps():
    assert sequence_notes(["远景", "近景", "中景", "近景", "近景"]) == []
    notes = sequence_notes(["远景", "近景", "近景", "待核对", "近景", "近景", "近景", "近景"])
    assert len(notes) == 2
    assert "5–8 张连续近景" in notes[0] and "环境" in notes[0]
    assert "未完整" in notes[1]
    assert len(sequence_notes(["待核对"] * 4)) == 1
