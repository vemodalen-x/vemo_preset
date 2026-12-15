import os
import time

import pytest
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication

from vemo.output import IG, RED
from vemo.review import OpenerReview
from vemo.store import initial
from vemo.studio import merge_fields, metrics
from vemo.ui import STYLE, Main
from vemo.widgets import Form


@pytest.fixture(scope="module")
def app():
    q = QApplication.instance() or QApplication([])
    q.setStyle("Fusion")
    q.setStyleSheet(STYLE)
    return q


def wait(w, app):
    stop = time.monotonic() + 30
    while w.worker and time.monotonic() < stop:
        app.processEvents()
        time.sleep(0.02)
    assert not w.worker
    app.processEvents()


def test_opener_dialog_scopes_and_crops_without_mutation(app):
    state = initial()
    state.update(
        openers={"个人作品集": "other", "Instagram 轮播": "a"},
        critique={"a": {"watch": "边缘"}, "other": {"keep": "背光"}},
        edits={"b": {"flag": "暂缓"}},
    )
    pairs = [(k, k, Image.new("RGB", (600, 300))) for k in "ab"]
    dialog = OpenerReview(None, pairs, state)
    assert dialog.preference.currentData() == "other"
    assert not dialog.preference.model().item(2).isEnabled()
    label = dialog.previews[0][0]
    assert label.pixmap().width() == 2 * label.pixmap().height()
    for frame, size in [("手机 3:4", (156, 208)), ("手机 4:5", (160, 200))]:
        dialog.frame.setCurrentText(frame)
        assert label.pixmap().size().toTuple() == size
    dialog.purpose.setCurrentText("小红书封面")
    dialog.preference.setCurrentIndex(1)
    dialog.purpose.setCurrentText("Instagram 轮播")
    assert dialog.preference.currentData() == "a"
    dialog.preference.setCurrentIndex(0)
    dialog.purpose.setCurrentText("个人作品集")
    assert dialog.preference.currentData() == "other"
    dialog.notes["a"]["watch"].clear()
    dialog.notes["b"]["keep"].setText("  光线  ")
    assert dialog.values() == (
        {"个人作品集": "other", "小红书封面": "a"},
        {"other": {"keep": "背光"}, "b": {"keep": "光线"}},
    )
    assert state["openers"] == {"个人作品集": "other", "Instagram 轮播": "a"}
    assert state["critique"]["a"] == {"watch": "边缘"}
    dialog.close()


def test_review_save_cancel_and_undo(tmp_path, app, monkeypatch):
    w = Main(tmp_path / "library", QSettings(str(tmp_path / "config.ini"), QSettings.IniFormat))
    folder = tmp_path / "photos"
    folder.mkdir()
    for color in ("red", "blue"):
        Image.new("RGB", (180, 240), color).save(folder / (color + ".jpg"))
    w.imported(w.db.scan(w.pid, folder))
    w.go(1)
    messages = []
    w.inform = lambda *args: messages.append(args)
    w.review_openers()
    assert "两张" in messages.pop()[0]
    w.wall.selectAll()
    first, second = w.selected()
    w.s["order"] = [first]
    w.save("旧顺序")
    before = w.db.state(w.pid)
    decisions = iter([False, True])

    def review(dialog):
        dialog.notes[second]["watch"].setText("裙摆边缘")
        dialog.preference.setCurrentIndex(2)
        return next(decisions)

    monkeypatch.setattr(OpenerReview, "exec", review)
    w.review_openers()
    wait(w, app)
    assert not messages and w.s == before
    w.review_openers()
    wait(w, app)
    assert not messages and w.s["order"] == [first]
    assert w.db.state(w.pid)["critique"][second] == {"watch": "裙摆边缘"}
    w.undo()
    assert w.s == before
    w.redo_edit()
    w.pick(2)
    assert w.s["order"] == [second, first]
    w.scores[second]["parts"][3] = 0
    w.scores[first]["parts"][3] = None
    w.series_review()
    result = messages.pop()[0]
    assert "第 1 张与参考" in result and "第 2 张与参考" not in result
    w.close()


def test_desktop(tmp_path, app, monkeypatch):
    monkeypatch.setattr(
        "vemo.ui.QSettings", lambda *args: QSettings(str(tmp_path / "config.ini"), QSettings.IniFormat)
    )
    w = Main(tmp_path / "文档")
    failures = []
    w.inform = lambda *a: failures.append(a)
    w.show()
    app.processEvents()
    assert w.tabs.currentIndex() == 1
    w.demo()
    wait(w, app)
    assert not failures and len(w.photos) == 30 and w.wall.count() == 30
    w.go(1)
    w.wall.setCurrentRow(1)
    k = w.current
    w.modify("stars", 4)
    assert w.edit(k)["stars"] == 4
    w.undo()
    assert not w.edit(k)
    w.redo_edit()
    assert w.edit(k)["stars"] == 4
    w.pick(9)
    app.processEvents()
    assert len(w.s["order"]) == 9 and w.wall.count() == 9
    w.wall.setCurrentRow(0)
    w.lock()
    first = w.s["order"][:]
    w.reorder(2, 0)
    assert first == w.s["order"]
    w.reorder(1, 2)
    assert first[1] == w.s["order"][2]
    w.go(2)
    w.reset_edits()
    assert w.edit(w.current)["recipe"]["amount"] == 0
    w.pool.waitForDone()
    for page in range(6):
        w.go(page)
        app.processEvents()
        assert w.grab().width() >= 1050
    for fn in [w.connections, w.style_form, w.brand_form, w.lead, w.weights, lambda: w.carousel(IG)]:
        QTimer.singleShot(60, lambda: app.activeModalWidget().reject())
        fn()
    monkeypatch.setattr(Form, "finish", lambda self, *args: True)
    w.go(4)
    w.draft_form(IG)
    w.draft_form(RED)
    assert len(w.draft_ids(RED)) == 6 and len(w.s["order"]) == 9
    assert w.s["drafts"][IG]["fields"] != w.s["drafts"][RED]["fields"]
    assert not failures
    w.close()


def test_locks_and_metrics():
    assert merge_fields({"a": "manual", "b": "auto"}, {"a": "new", "b": "new"}, ["a"]) == {
        "a": "manual",
        "b": "new",
    }
    assert metrics([]) == (0, 0, "暂无数据")
    assert metrics([{"阶段": "无效"}, {"阶段": "已预约"}, {"阶段": "跟进中"}]) == (2, 1, "50%")


def test_creator_ui(tmp_path, app, monkeypatch):
    from datetime import date, timedelta

    from vemo.creator import stash
    from vemo.studio import revenue_by_source

    w = Main(tmp_path / "data", QSettings(str(tmp_path / "config.ini"), QSettings.IniFormat))
    errors = []
    w.inform = lambda *a: errors.append(a)
    w.show()
    w.demo()
    wait(w, app)
    w.pick(9)
    w.pool.waitForDone()
    w.go(6)
    for fn in [w.profile_form, w.study, w.video_form, w.brief]:
        QTimer.singleShot(45, lambda: app.activeModalWidget().reject())
        fn()
    monkeypatch.setattr(Form, "finish", lambda self, *a: True)
    w.profile_form()
    assert w.creator["profile"]["frequency"] == 2
    w.toggle_task({"day": 1})
    w.check_shot("录屏（手工核对）", True)
    w.bulk()
    assert w.page == 7 and len(w.creator["queue"]) == 10
    w.open_draft(w.queue_choice())
    w.cover_lab(w.s["drafts"][RED])
    assert w.s["drafts"][RED]["variant"] == "A"
    old = w.s["drafts"][RED]
    old["posted"] = "manual"
    stash(w.s, RED)
    w.draft_form(RED)
    assert w.creator["queue"][old["id"]]["posted"] == "manual"
    assert "posted" not in w.s["drafts"][RED] and len(w.creator["queue"]) == 11
    w.go(8)
    rows = [
        dict(
            平台=RED,
            账号="测试",
            帖子=str(i),
            发布日=(date.today() - timedelta(days=i + 4)).isoformat(),
            小时=72,
            类型="调色拆解" if i % 2 else "作品展示",
            封面="A",
            触达=100,
            收藏=20 if i % 2 else 10,
        )
        for i in range(6)
    ]
    w.creator["metric"] = "收藏率"
    w.store_records(rows)
    assert w.report["winner"] == "调色拆解"
    w.apply_report()
    assert w.page == 6 and "调色拆解" in w.brief_text()
    w.single_form(w.creator["experiment"]["kind"], target=RED)
    d = w.s["drafts"][RED]
    assert d["kind"] == "调色拆解"
    w.s["recipe"]["amount"] = 34
    monkeypatch.setattr("vemo.studio.ask", lambda *a: True)
    w.draft_form(RED)
    assert "34%" in w.s["drafts"][RED]["fields"]["正文"]
    w.go(5)
    w.lead()
    assert revenue_by_source(w.s["leads"])[0][2] == 1
    w.load()
    assert w.creator["done"] == [1] and w.creator["checklist"]["录屏（手工核对）"]
    assert not errors
    w.close()


def test_business_funnel():
    from vemo.studio import revenue_by_source

    base = dict(平台=RED, 阶段="跟进中", 报价金额=1000)
    base["帖子 ID 或链接"] = "001"
    leads = [
        base,
        dict(base, 阶段="已完成", 实收金额=860),
        dict(base, 阶段="无效"),
        dict(base, 平台=IG, 阶段="已预约", 实收金额=100),
    ]
    assert revenue_by_source(leads) == [(RED, "001", 2, 1, "50%", 860), (IG, "001", 1, 1, "100%", 100)]
    assert metrics(leads) == (3, 2, "67%")


def test_series_consent_and_locks(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QCheckBox

    from vemo.creator import activate

    w = Main(tmp_path / "data", QSettings(str(tmp_path / "config.ini"), QSettings.IniFormat))
    w.s["order"] = ["1"]
    d = dict(
        id="1",
        platform=RED,
        ids=["1"],
        locks=["标题"],
        fields={"标题": "已锁定", "开头": "第一句", "结尾": "第二句", "正文": "示例内容"},
        versions=[w.edit_signature("1")],
        reminder="2026-01-01",
    )
    activate(w.s, dict(d, id="2", posted="manual"))
    activate(w.s, dict(d, id="3", versions=["invalid"]))
    activate(w.s, d)
    calls = []

    class MockAi:
        def query(self, method, info, keys, cancel):
            calls.append(method)
            assert method == "series" and set(keys) == {"1-开头", "1-结尾"}
            assert len(info) == 1
            return {"1-开头": "新开头", "1-结尾": "新结尾"}

    monkeypatch.setattr(w, "run", lambda label, job, done: done(job(None, None)))
    monkeypatch.setattr(w, "ai", MockAi)
    monkeypatch.setattr(Form, "finish", lambda *args: False)
    w.ai_series()
    assert not calls

    def choose(form, *a):
        boxes = form.findChildren(QCheckBox)
        boxes[0].setChecked(True)
        return True

    monkeypatch.setattr(Form, "finish", choose)
    monkeypatch.setattr(w, "save", lambda *a: None)
    w.ai_series()
    assert calls == ["series"]
    assert w.creator["queue"]["1"]["fields"] == w.s["drafts"][RED]["fields"]
    assert w.creator["queue"]["1"]["fields"]["标题"] == "已锁定"
    assert w.creator["queue"]["1"]["fields"]["开头"] == "新开头"
    assert w.creator["queue"]["1"]["fields"]["结尾"] == "第二句"
    assert w.creator["queue"]["2"]["fields"]["开头"] == "第一句"
    w.close()


def test_workshop_flow(app, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QCheckBox

    from vemo.studies import LESSONS
    from vemo.study_tools import alternatives
    from vemo.workshop import Frame

    w = Main(tmp_path / "library", QSettings(str(tmp_path / "cfg.ini"), QSettings.IniFormat))
    w.show()
    w.go(9)
    assert not w.trial
    w.demo()
    wait(w, app)
    w.go(9)
    messages = []
    w.inform = lambda *a: messages.append(a)
    for key in LESSONS:
        w.change_study_view(lesson_key=key)
        app.processEvents()
        assert len(w.trial["ids"]) == 6 and not w.s["order"] and not w.s["study"]
        assert len([v for v in w.findChildren(Frame) if v.isVisible()]) == 6
    w.change_study_view(lesson_key="moment")
    choices = alternatives(w.photos, w.s, w.trial, 0)
    assert choices
    for fn in [lambda: w.frame_info(0), lambda: w.compare_choices(0, choices), w.report_cut]:
        QTimer.singleShot(50, lambda: app.activeModalWidget().reject())
        fn()

    def confirm(form, *args):
        if "留下哪张" in form.fields:
            form.fields["留下哪张"].setCurrentIndex(1)
        if "我的观察" in form.fields:
            form.fields["我的观察"].setPlainText("边缘的线条把视线引向另一侧。")
        return True

    monkeypatch.setattr(Form, "finish", confirm)
    w.compare_choices(0, choices)
    w.change_study_view(show_tone=False)
    selected = w.trial["ids"][:]
    assert selected[0] == choices[0][0] and not w.s["order"]
    w.accept_cut()
    assert w.page == 3 and w.s["order"] == selected
    assert LESSONS["moment"].question in w.brief_text()
    w.go(9)
    w.tone_dialog()
    assert w.s["edits"][selected[0]]["recipe"]["name"] == "银盐街景"
    w.undo()
    assert w.s["order"] == selected and not w.edit(selected[0]).get("recipe")
    w.redo_edit()
    w.go(9)
    w.save_topic()
    w.practice_post()
    assert w.page == 4 and w.s["drafts"][RED]["locks"] == ["正文"]
    assert w.s["drafts"][RED]["ids"] == selected
    w.go(9)
    calls = []

    class FakeAI:
        def query(self, method, info, keys, images, cancel):
            calls.append(method)
            assert set(images) == {"2"}
            assert images["2"].startswith("data:image/jpeg;base64,")
            assert "path" not in str(info)
            return {k: "模拟点评" for k in keys}

    monkeypatch.setattr(w, "ai", FakeAI)
    monkeypatch.setattr(w, "run", lambda label, job, done: done(job(None, None)))
    monkeypatch.setattr(Form, "finish", lambda *args: False)
    w.ai_study()
    assert calls == []

    def select_only_second(form, *args):
        rows = form.findChildren(QCheckBox)
        assert all(not c.isChecked() for c in rows)
        rows[1].setChecked(True)
        return True

    monkeypatch.setattr(Form, "finish", select_only_second)
    w.ai_study()
    assert calls == ["study"] and w.s["study_reviews"]["moment"]["frames"] == ["2"]
    w.disable_study()
    assert not w.s["study"] and w.s["order"] == selected
    assert w.edit(selected[0])["recipe"]["name"] == "银盐街景"
    w.close()


def test_cyclic_swaps_and_local_history(app, tmp_path, monkeypatch):
    from vemo.example import sample
    from vemo.study_tools import alternatives

    w = Main(tmp_path / "data", QSettings(str(tmp_path / "cfg.ini"), QSettings.IniFormat))
    w.db.scan(w.pid, sample(tmp_path / "插画"))
    w.load()
    seven = list(w.photos)[:7]
    w.s["edits"] = {k: dict(group=" A ", flag="保留" if k in seven else "排除") for k in w.photos}
    w.change_study_view(show_tone=False)

    def pick_next(form, *args):
        form.fields["留下哪张"].setCurrentIndex(1)
        return True

    monkeypatch.setattr(Form, "finish", pick_next)
    original = w.trial["ids"][:]
    history = [original]
    for index in (0, 1, 0):
        options = alternatives(w.photos, w.s, w.trial, index)
        assert len(options) == 1
        w.compare_choices(index, options)
        history.append(w.trial["ids"][:])
    final = [original[1], original[0], *original[2:]]
    assert w.trial["ids"] == final
    assert set(w.trial["why"]) == set(final)
    assert not w.s["order"]
    w.mark_shot([final[0]], "近景")
    assert w.trial["ids"] == final
    w.undo()
    assert w.trial["ids"] == history[-2] and w.edit(final[0])["shot"] == "近景"
    w.redo_edit()
    assert w.trial["ids"] == final
    monkeypatch.setattr("vemo.workshop.ask", lambda *a: False)
    w.change_study_view(cut_count=3)
    assert w.cut_count == 6 and w.trial["ids"] == final
    w.s["edits"][final[1]]["flag"] = "暂缓"
    w.go(9)
    assert w.trial is None and w.swap_history
    w.s["edits"][final[1]]["flag"] = "保留"
    w.go(9)
    w.accept_cut()
    assert w.s["order"] == final and not w.swap_history
    w.undo()
    assert w.s["order"] == []
    w.close()


def run_dialog(app, opener, interact):
    """Exercise real modal validation. Propagate failures out of Qt callbacks."""
    errors = []

    def exercise():
        form = app.activeModalWidget()
        try:
            interact(form)
        except Exception as exc:
            errors.append(exc)
        finally:
            if form.isVisible():
                form.reject()

    QTimer.singleShot(40, exercise)
    opener()
    if errors:
        raise errors[0]


def test_practice_subset_and_recovery(app, tmp_path, monkeypatch):
    from PySide6.QtCore import Qt

    from vemo.example import sample

    def window():
        return Main(tmp_path / "db", QSettings(str(tmp_path / "cfg.ini"), QSettings.IniFormat))

    w = window()
    w.db.scan(w.pid, sample(tmp_path / "photos"))
    w.load()
    w.change_study_view(cut_count=12, show_tone=False)
    w.accept_cut()
    w.go(9)
    order = w.s["order"][:]
    assert len(order) == 12
    note = "第十二张里，街灯刚刚亮起。"

    def too_many(form):
        choices = form.fields["按作品顺序选图"]
        assert choices.count() == 12
        form.fields["我的观察"].setPlainText(note)
        choices.item(11).setCheckState(Qt.Checked)
        form.accept()
        assert form.isVisible() and form.fields["我的观察"].toPlainText() == note
        choices.item(0).setCheckState(Qt.Unchecked)
        form.reject()

    run_dialog(app, w.practice_post, too_many)
    assert not w.s["drafts"]
    w.close()
    w = window()
    w.go(9)

    def recover(form):
        assert form.fields["我的观察"].toPlainText() == note
        choices = form.fields["按作品顺序选图"]
        assert (
            choices.item(0).checkState() == Qt.Unchecked and choices.item(11).checkState() == Qt.Checked
        )
        form.accept()
        assert not form.isVisible()

    run_dialog(app, w.practice_post, recover)
    draft = w.s["drafts"][RED]
    assert draft["ids"] == order[1:10] + [order[11]]
    assert draft["fields"]["正文"] == note
    assert draft["versions"] == [w.edit_signature(k) for k in draft["ids"]]
    assert w.s["order"] == order and w.page == 4
    assert not w.db.cache(f"practice/{w.pid}/moment")
    w.close()


def test_stale_practice_text_needs_explicit_binding(app, tmp_path, monkeypatch):
    from copy import deepcopy

    from vemo.example import sample
    from vemo.study_tools import lesson_draft

    w = Main(tmp_path / "db", QSettings(str(tmp_path / "cfg.ini"), QSettings.IniFormat))
    w.db.scan(w.pid, sample(tmp_path / "photos"))
    w.load()
    keys = list(w.photos)
    w.s.update(order=keys[:3], study=dict(key="moment", weight=35))
    old = lesson_draft(w.s, RED, "第三张的影子。", w.edit_signature)
    old.pop("study_key")  # Legacy exercise post.
    w.open_draft(deepcopy(old))
    w.s["order"] = keys[3:9]
    w.save("新系列")
    warnings = []
    monkeypatch.setattr(w, "inform", lambda *args: warnings.append(args[0]))
    w.prepare(RED)
    assert warnings and "版本" in warnings[0]
    calls = []

    def confirm(parent, title, text):
        calls.append(text)
        return len(calls) == 2

    monkeypatch.setattr("vemo.studio.ask", confirm)

    def edit(form):
        field = form.fields["作品编号与顺序"]
        assert not field.text()
        form.accept()
        assert form.isVisible() and not calls
        field.setText("3,2,1")
        form.accept()
        assert form.isVisible() and w.s["drafts"][RED] == old
        assert w.creator["queue"][old["id"]] == old
        form.accept()
        assert not form.isVisible()

    run_dialog(app, lambda: w.draft_form(RED), edit)
    assert len(calls) == 2 and old["fields"]["正文"] in calls[0]
    new = w.s["drafts"][RED]
    assert new["ids"] == list(reversed(keys[3:6]))
    assert new["locks"] == ["正文"] and new["fields"]["正文"] == old["fields"]["正文"]
    assert w.creator["queue"][old["id"]] == new
    w.s["recipe"]["amount"] -= 1

    def version_change(form):
        form.accept()
        assert form.isVisible()

    run_dialog(app, lambda: w.draft_form(RED), version_change)
    assert len(calls) == 3 and w.s["drafts"][RED] == new
    w.undo()
    assert w.s["drafts"][RED] == old
    w.close()


def test_tiff_and_mock_lightroom_versions(app, tmp_path, monkeypatch):
    from pathlib import Path

    from PIL import Image
    from PySide6.QtWidgets import QPushButton

    from vemo.bridge import Bridge
    from vemo.develop import recipe_for
    from vemo.images import SRGB_HASH
    from vemo.util import atomic, digest, encoded, fingerprint

    def window():
        return Main(tmp_path / "db", QSettings(str(tmp_path / "cfg.ini"), QSettings.IniFormat))

    files = tmp_path / "原片"
    files.mkdir()
    path = files / "一.jpg"
    Image.new("RGB", (200, 280), "navy").save(path)
    k = fingerprint(path)
    w = window()
    w.db.scan(w.pid, files)
    w.load()
    w.current = k
    monkeypatch.setattr("vemo.editing.openfile", lambda *args: None)
    errors = []
    w.inform = lambda *args: errors.append(args)
    w.tiff_out()
    wait(w, app)
    sent = w.edit(k)["sent"]
    assert sent["icc"] == SRGB_HASH and sent["depth"] == 8
    w.close()

    w = window()
    w.current = k
    w.inform = lambda *args: errors.append(args)
    monkeypatch.setattr("vemo.editing.QFileDialog.getOpenFileName", lambda *a: (sent["path"], ""))
    w.tiff_in()
    wait(w, app)
    saved = w.edit(k)
    assert saved["return"] != sent["path"]
    assert saved["return_info"]["sha256"] == fingerprint(saved["return"])
    assert saved["return_info"]["version"] == sent["version"]
    w.undo()
    assert "return" not in w.edit(k)
    bridge = Bridge(w.setting("bridge"))
    atomic(bridge.root / "connection.json", encoded(dict(protocol=1, catalog="mock")))
    recipe = digest(recipe_for(w.s, k))
    j = bridge.enqueue(path, k, {}, recipe)
    w.s["tasks"][j] = dict(k=k, name=path.name, recipe=recipe, operation="trial")
    receipt = dict(bridge.details(j), status="ok", params={})
    atomic(bridge.root / "done" / (j + ".json"), encoded(receipt))
    output = bridge.root / "out" / receipt["output"]
    Image.new("RGB", (200, 280), "orange").save(output)
    monkeypatch.setattr("vemo.connections.compare", lambda *args: None)
    monkeypatch.setattr("vemo.connections.ask", lambda *args: True)

    def preview(form):
        next(b for b in form.findChildren(QPushButton) if b.text() == "查看回传").click()

    run_dialog(app, w.lightroom, preview)
    wait(w, app)
    assert not errors
    assert w.s["trial"] == j
    assert w.edit(k)["return_info"] == dict(task=j, photo=k, recipe=recipe, sha256=fingerprint(output))
    dest = Path(w.edit(k)["return"])
    assert dest.parent == w.db.root / "versions" and fingerprint(dest) == fingerprint(output)
    assert fingerprint(path) == k
    w.close()
