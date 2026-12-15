import csv
import io
from datetime import date, timedelta

import pytest
from PIL import Image, ImageChops

from vemo.creator import (
    activate,
    eligibility,
    make_batch,
    plan,
    positioning,
    shooting_list,
    stash,
)
from vemo.example import sample
from vemo.insights import FIELDS, Insights, breakdown, normalized, parse_csv, rate
from vemo.output import IG, RED, compose, export
from vemo.ranking import ranked
from vemo.store import Library


def record(n, score=10, **extra):
    return dict(
        dict(
            平台=RED,
            账号="a",
            帖子=str(n),
            发布日=(date.today() - timedelta(days=10 - n)).isoformat(),
            小时=72,
            类型="调色拆解",
            封面="B",
            触达=100,
            收藏=score,
        ),
        **extra,
    )


def test_import_and_comparisons(tmp_path):
    db = Library(tmp_path)
    store = Insights(db)
    file = io.StringIO()
    writer = csv.DictWriter(file, FIELDS)
    writer.writeheader()
    writer.writerows(
        [record(i, 10 + i) for i in range(4)]
        + [record(i, 1, 类型="作品展示") for i in range(4, 7)]
        + [record(1, 99, 小时=24), record(1, 80, 账号="other"), record(1, 80, 平台=IG)]
    )
    rows = parse_csv(file.getvalue().encode("utf-8-sig"))
    store.ingest(rows)
    store.ingest(rows)
    assert len(store.records()) == 10
    r = breakdown(store.records(), RED, "a", 72, "收藏率")
    assert r["winner"] == "调色拆解" and r["totals"]["触达"] == 700 and r["totals"]["收藏"] == 49
    assert r["totals"]["分享"] is None
    assert rate(normalized(record(1, 触达=0)), "收藏率") is None
    assert rate(normalized(record(1, 0)), "收藏率") == 0
    assert len(breakdown(store.records(), RED, "a", 72, "收藏率", 7)["rows"]) == 3
    with pytest.raises(ValueError):
        store.ingest([record(8), record(1, 小时=168, 类型="其他")])
    assert len(store.records()) == 10
    with pytest.raises(ValueError):
        parse_csv((file.getvalue() + "bad,line\n").encode())
    store.delete(rows[0])
    assert len(store.records()) == 9


def test_growth_plan():
    p = dict(direction="调色与后期", frequency=2)
    assert positioning(p, "城市")["pillar"] == "调色拆解"
    tasks = plan("2024-02-26", p, "夜景")
    assert tasks[-1]["date"] == "2024-03-26" and len(tasks) == 30
    assert sum("起草" in d["title"] for d in tasks[3:10]) == 2


def test_factory_and_safety(tmp_path):
    db = Library(tmp_path / "db")
    pid = next(iter(db.projects()))
    s = db.state(pid)
    db.scan(pid, sample(tmp_path / "images"))
    photos = db.photos(pid)
    scores = ranked(photos, s)
    s["order"] = list(scores)[:8]
    assert not eligibility(s, "成长记录")[0]
    assert shooting_list(s, photos)
    batch = make_batch(s, photos, scores, RED, "2025-02-01", 3, str, preferred="色彩灵感")
    assert batch[0]["kind"] == "色彩灵感" and len(batch) == 5
    for item in batch:
        activate(s, item)
    assert len(s["creator"]["queue"]) == 5 and not make_batch(
        s, photos, scores, RED, "2025-02-01", 3, str
    )
    split = next(d for d in batch if d["kind"] == "原片对比")
    k = split["ids"][0]
    s["edits"][k] = {"rights": True}
    with pytest.raises(ValueError, match="原片对比"):
        export(tmp_path, photos, s, [k], RED, split["fields"], draft=split)
    _, files = export(tmp_path, photos, s, [k], RED, split["fields"], draft=split, allow_before=True)
    result = Image.open(files[0])
    assert result.size == (1080, 1350) and not result.getexif()
    s["drafts"][RED]["fields"]["标题"] = "更改"
    stash(s, RED)
    db.save(pid, s, "测试")
    assert db.state(pid)["creator"]["queue"][batch[-1]["id"]]["fields"]["标题"] == "更改"


def test_real_cover_pixels():
    im = Image.new("RGB", (500, 600), "#fedcba")
    ref = compose(im, dict(platform=IG, fields={}), 0)
    changed = compose(im, dict(platform=IG, fields={}, cover=dict(text="One", band=True)), 0)
    assert ImageChops.difference(ref, changed).getbbox()
    palette = compose(im, dict(platform=IG, fields={}, layout="palette"), 0)
    assert ImageChops.difference(ref, palette).getbbox()


def test_posted_revisions(tmp_path):
    from vemo.creator import editable

    db = Library(tmp_path / "db")
    pid = next(iter(db.projects()))
    s = db.state(pid)
    db.scan(pid, sample(tmp_path / "images"))
    photos = db.photos(pid)
    scores = ranked(photos, s)
    s["order"] = list(scores)[:8]

    def batch():
        return make_batch(s, photos, scores, IG, "2025-02-01", 3, str)

    drafts = batch()
    drafts[0]["posted"] = "receipt"
    for draft in drafts:
        activate(s, draft)
    assert [d["kind"] for d in batch()] == [drafts[0]["kind"]]
    revision = editable(drafts[0])
    assert revision["id"] != drafts[0]["id"] and "posted" not in revision
    assert "posted" in drafts[0]


def test_reel_guard_and_encoding(tmp_path):
    import shutil

    from vemo.reel import portrait_frame, render_reel
    from vemo.store import initial

    s = initial()
    test = tmp_path / "样本.jpg"
    source = Image.new("RGB", (320, 240), "navy")
    source.save(test)
    frame = portrait_frame(source, 0, 2, "中文")
    assert frame.size == (1080, 1920)
    from vemo.util import fingerprint

    second = tmp_path / "样本-2.jpg"
    Image.new("RGB", (320, 240), "red").save(second)
    photos = {fingerprint(f): {"path": str(f), "f": {"brightness": 100}} for f in (test, second)}
    ids = list(photos)
    enc = shutil.which("ffmpeg")

    def generate():
        return render_reel(tmp_path, photos, s, ids, "示例", 1, enc)

    with pytest.raises(ValueError, match="展示权"):
        generate()
    s["edits"] = {k: dict(rights=True) for k in ids}
    s["recipe"]["amount"] = 0
    if enc:
        output = generate()
        assert output.read_bytes()[4:8] == b"ftyp"
        test.write_bytes(b"changed")
        with pytest.raises(ValueError, match="原片已改变"):
            generate()
        assert list(tmp_path.glob("*.mp4")) == [output]


def test_missing_metric_and_ties():
    rows = [normalized(record(i, 10, 类型="调色拆解" if i % 2 else "作品展示")) for i in range(6)]
    r = breakdown(rows, RED, "a", 72, "收藏率")
    assert not r["winner"] and "相同" in r["tip"]
    rows.append(normalized(record(7, score=None, 触达=10000)))
    assert breakdown(rows, RED, "a", 72, "收藏率")["totals"]["收藏率"] == 0.1
    rows[0]["触达"] = 0
    assert not breakdown(rows, RED, "a", 72, "收藏率")["winner"]


def test_v1_migration_and_snapshots_survive_project_undo(tmp_path):
    from vemo.store import initial

    db = Library(tmp_path / "资料库")
    pid = next(iter(db.projects()))
    old = initial()
    old.pop("creator")
    old["drafts"][IG] = {"ids": ["1"], "reminder": "2025-12-01", "fields": {"首句": "旧文案"}}
    db.save(pid, old, "测试旧版")
    before = db.state(pid)
    assert before["creator"]["queue"]["legacy-" + IG]["fields"]["首句"] == "旧文案"
    assert before["drafts"][IG]["platform"] == IG
    Insights(db).ingest([record(1)])
    db.save(pid, before, "已载入")
    db.restore(pid)
    assert db.state(pid) == before and len(Insights(db).records()) == 1
    assert "creator" not in old
    backup = db.backup(tmp_path)
    stored = Library(backup)
    assert stored.state(pid) == before and Insights(stored).records() == Insights(db).records()
