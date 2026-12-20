"""The private library, public reading list and local review workflow."""

from collections import Counter
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QLineEdit, QListWidget, QMessageBox

from .ballot_ui import BlindReview
from .blind import Ballot, make_deck
from .develop import render
from .fieldnotes import STUDIES, find_studies
from .images import read
from .lookbook import build_index, filter_index
from .regions import FaceDialog
from .taste import (
    SCENES,
    SIDES,
    detector,
    face_regions,
    learn,
    match_pairs,
    predict_photo,
    recipe,
    recommended,
    scene,
)
from .util import check_cancel
from .widgets import Form, btn, combo, label, num, row, show_image

PROFILE = "taste-profile-v1"
GALLERY = "private-gallery-v1"
VOTES = "blind-decisions-v1"


def store_choices(db, key, reports):
    votes = db.cache(VOTES) or {}
    votes[key] = [dict(scene=r["scene"], style=r["style"], reason=r["reason"]) for r in reports]
    db.cache(VOTES, votes)


def open_ballot(parent, folder, db):
    def save(key, rows):
        if db:
            store_choices(db, key, rows)

    try:
        ballot = Ballot(folder)
        dialog = BlindReview(parent, ballot, None if ballot.benchmark else save)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError) as e:
        QMessageBox.warning(parent, "盲选包无法打开", str(e))
        return 1
    dialog.exec()
    dialog.deleteLater()
    return 0


def fieldnotes(parent):
    d = Form(parent, "审美参考库", 810, 630)
    groups = combo(["全部类别", *dict.fromkeys(r.group for r in STUDIES)])
    query = QLineEdit()
    query.setPlaceholderText("搜索作者、平台或技法")
    d.form.addRow(row(groups, query))
    listing = QListWidget()
    listing.setMinimumHeight(248)
    d.form.addRow(listing)
    source = label("", "accent")
    task = label("")
    d.form.addRow(source)
    d.form.addRow(task)
    items = []

    def select(i):
        item = items[i] if i >= 0 else None
        source.setText(item.source + "   /   " + item.group if item else "没有匹配项")
        task.setText(item.action if item else "")
        link.setEnabled(bool(item))

    def filter_items():
        listing.clear()
        items[:] = find_studies(groups.currentText() if groups.currentIndex() else "", query.text())
        listing.addItems([r.title + "    ·    " + r.source for r in items])
        if items:
            listing.setCurrentRow(0)
        else:
            select(-1)

    def visit():
        QDesktopServices.openUrl(QUrl(items[listing.currentRow()].url))

    link = btn("在浏览器查看原作或教程", visit)
    d.form.addRow(row(link, None, label("点开链接才会联网。练习由工作台编写。", "muted")))
    query.textChanged.connect(filter_items)
    groups.currentIndexChanged.connect(filter_items)
    listing.currentRowChanged.connect(select)
    filter_items()
    d.finish("完成", cancel=False)
    d.deleteLater()


def lookbook(parent, index):
    d = Form(parent, "我的样片", 920, 695)
    light = combo(["全部明暗", *SCENES])
    face = combo(["所有类型", "人像候选", "其他画面"])
    shape = combo(["所有画幅", "横幅", "竖幅", "方形"])
    hue = combo(["全部色彩", "偏暖", "相近", "偏冷"])
    search = QLineEdit()
    search.setPlaceholderText("输入拍摄目录或文件名")
    d.form.addRow(row(light, face, shape, hue))
    d.form.addRow(search)
    position = label("", "accent")
    note = label("", "muted")
    d.form.addRow(position)
    d.form.addRow(note)
    rows = []
    slots = []
    for _ in range(2):
        group = []
        for _ in range(3):
            photo = label("")
            photo.setAlignment(Qt.AlignCenter)
            photo.setFixedSize(260, 183)
            group.append(photo)
        d.form.addRow(row(*group))
        slots.extend(group)
    offset = 0
    root = Path(index["root"]).resolve()

    def page(delta):
        nonlocal offset
        offset = max(0, min(offset + delta, max(0, (len(rows) - 1) // 6 * 6)))
        position.setText(f"{len(rows)} 张    /    第 {offset // 6 + 1 if rows else 0} 页")
        for n, widget in enumerate(slots):
            widget.clear()
            widget.setToolTip("")
            if offset + n >= len(rows):
                continue
            rec = rows[offset + n]
            file = (root / rec["file"]).resolve()
            if not file.is_relative_to(root):
                continue
            try:
                show_image(widget, read(file, 390), 258, 181)
                widget.setToolTip(rec["file"])
            except (OSError, ValueError):
                widget.setText("原图离线")

    def refresh():
        nonlocal offset
        rows[:] = filter_index(
            index,
            search.text(),
            light=light.currentText() if light.currentIndex() else None,
            portrait=[None, True, False][face.currentIndex()],
            frame=shape.currentText() if shape.currentIndex() else None,
            hue=hue.currentText() if hue.currentIndex() else None,
        )
        offset = 0
        page(0)

    note.setText("悬停查看文件名。按缩略图明暗和红蓝均值分类，人像候选可能误检或漏检。")
    for w in [light, face, shape, hue]:
        w.currentIndexChanged.connect(refresh)
    search.returnPressed.connect(refresh)
    d.form.addRow(
        row(btn("上一页", lambda: page(-6)), btn("下一页", lambda: page(6)), None, btn("搜索", refresh))
    )
    refresh()
    d.finish("完成", cancel=False)
    d.deleteLater()


class Lab:
    def taste_lab(self):
        data = self.db.cache(PROFILE)
        gallery = self.db.cache(GALLERY)
        votes = [v for group in (self.db.cache(VOTES) or {}).values() for v in group]
        d = Form(self, "审美实验室   /   3.0", 740, 657)
        d.note("01    参考与观察", "accent")
        d.form.addRow(
            row(
                btn(f"摄影与杂志 · {len(STUDIES)}", lambda: fieldnotes(d)),
                btn(
                    "我的样片 · " + str(len(gallery["rows"]) if gallery else 0),
                    lambda: lookbook(d, gallery) if gallery else execute(self.index_photos),
                ),
                btn("重建索引", lambda: execute(self.index_photos)),
            )
        )
        d.note("02    从自己的手修照片学习", "accent")
        if data:
            counts = Counter(scene(r["x"]) for r in data["samples"])
            text = "   ·   ".join(f"{k} {counts[k]}" for k in SCENES)
            d.note(
                f"可用 {len(data['samples'])} 对   /   匹配 {data['matched']} 对   /   解码失败 {data['unreadable']} 对\n"
                + text
            )
        else:
            d.note("选择手修 JPG 和 RAW 目录。建议选取其他拍摄批次，单独保留待测试的场次。")
        d.form.addRow(
            row(
                btn("选择目录学习", lambda: execute(self.learn_style)),
                None,
                label("仅本地处理 · 资料库备份包含学习数据", "muted"),
            )
        )
        d.note("03    应用与盲选", "accent")
        style = combo(["按盲选偏好", *SIDES])
        strength = num(75)
        d.form.addRow(row(style, label("强度 %", wrap=False), strength, None))
        ids = self.selected() if self.page < 4 else []
        available = [k for k in ids if not self.edit(k).get("return")]
        mark = btn("指定人脸", lambda: execute(lambda: self.mark_face(available[0])))
        mark.setEnabled(len(ids) == 1 and len(available) == 1)
        d.form.addRow(row(mark, label("单选一张，可手动框选侧脸或跳过背影。", "muted"), None))
        d.note(
            f"选择了 {len(ids)} 张，将处理 {len(available)} 张。跳过已有外部回传。应用配方可撤销，制作盲选包不改当前编辑。"
        )
        apply = btn(
            "应用到选中照片",
            lambda: execute(
                lambda: self.personalize(available, data, style.currentText(), strength.value(), votes)
            ),
        )
        create = btn(
            "制作三版盲选包",
            lambda: execute(lambda: self.blind_render(available, data, strength.value())),
        )
        for button in [apply, create]:
            button.setEnabled(bool(data and available))
        d.form.addRow(
            row(apply, create, btn("打开盲选包", lambda: execute(self.browse_ballot), "primary"))
        )
        d.note(
            f"已记录 {len(votes)} 次结果。揭晓后按明暗统计各方向票数，平票优先个人版。重复揭晓同一包将更新记录。"
        )
        if votes:
            d.note("   ·   ".join(f"{light} → {recommended(votes, light)}" for light in SCENES))

        def execute(fn):
            d.accept()
            fn()

        d.finish("关闭", cancel=False)
        d.deleteLater()

    def browse_ballot(self):
        path = QFileDialog.getExistingDirectory(self, "选择含 deck.json 的目录")
        if path:
            open_ballot(self, path, self.db)

    def mark_face(self, k):
        path = self.photos[k]["path"]

        def load(p, c):
            regions = face_regions(read(path, 384), detector())
            check_cancel(c)
            return read(path, 1600), regions

        def present(result):
            image, automatic = result
            d = FaceDialog(self, image, automatic, self.edit(k).get("face_regions"))
            if d.exec():
                self.set_face_regions(k, d.view.override, automatic)
            d.deleteLater()

        self.run("读取人脸区域", load, present)

    def set_face_regions(self, k, regions, automatic):
        edit = self.s["edits"].setdefault(k, {})
        if regions is None:
            edit.pop("face_regions", None)
        else:
            edit["face_regions"] = regions
        active = edit.get("recipe", {}).get("learned")
        if active:
            active["regions"] = automatic if regions is None else regions
        self.save("更新人脸位置")

    def predict_for(self, k, data, model):
        return predict_photo(data, self.photos[k]["path"], model, self.edit(k).get("face_regions"))

    def index_photos(self):
        path = QFileDialog.getExistingDirectory(self, "选择要浏览的手修 JPG 目录")
        if path:

            def done(index):
                if not index["rows"]:
                    return self.inform("没有找到可用的 JPG")
                self.db.cache(GALLERY, index)
                lookbook(self, index)

            self.run("索引样片", lambda p, c: build_index(path, progress=p, cancel=c), done)

    def learn_style(self):
        jpg = QFileDialog.getExistingDirectory(self, "第一步 · 选择手修 JPG 目录")
        raw = QFileDialog.getExistingDirectory(self, "第二步 · 选择 RAW 目录") if jpg else None
        if not raw:
            return

        def train(p, c):
            pairs, stats = match_pairs(jpg, raw, p, c)
            return learn(pairs, p, c), stats

        def done(result):
            data, stats = result
            self.db.cache(PROFILE, data)
            self.inform(
                f"扫描 {stats['scanned']} 张，匹配 {stats['matched']} 对，其中 {len(data['samples'])} 对用于学习。已更新个人配方。"
            )

        self.run("学习调色", train, done)

    def apply_personal_group(self, ids, value):
        data = self.db.cache(PROFILE)
        if not data:
            return self.inform("批量应用需要重新定位每张照片的人脸。请先在审美实验室学习个人配方。")
        available = [k for k in ids if not self.edit(k).get("return")]
        if not available:
            return self.inform("没有可应用的照片，已跳过外部回传。")
        self.personalize(
            available, data, value["learned"]["style"], value["amount"], [], value.get("protect", True)
        )

    def personalize(self, ids, data, style, strength, votes, protect=True):
        def work(p, c):
            results = {}
            model = detector()
            for i, k in enumerate(ids):
                check_cancel(c)
                p(i, len(ids), "估计场景调色")
                prediction = self.predict_for(k, data, model)
                direction = style if style in SIDES else recommended(votes, prediction["scene"])
                results[k] = recipe(prediction, direction, strength)
                results[k]["protect"] = protect
            check_cancel(c)
            return results

        def done(results):
            for k, value in results.items():
                self.s["edits"].setdefault(k, {})["recipe"] = value
            self.save("应用个人调色")
            self.go(2)

        self.run("应用个人调色", work, done)

    def blind_render(self, ids, data, strength):
        if not strength:
            return self.inform("请设置大于零的强度，避免生成三个相同版本。")
        path = QFileDialog.getExistingDirectory(self, "选择本地盲选包保存位置")
        if not path:
            return

        def frames(p, c):
            model = detector()
            for i, k in enumerate(ids):
                check_cancel(c)
                p(i, len(ids), "从原片生成三种方向")
                photo = self.photos[k]
                im = read(photo["path"], 2400)
                prediction = self.predict_for(k, data, model)
                images = {s: render(im, recipe(prediction, s, strength), photo["f"], c) for s in SIDES}
                yield dict(series="试片", scene=prediction["scene"], images=images)

        self.run(
            "本地盲选小样",
            lambda p, c: make_deck(path, frames(p, c), c),
            lambda folder: open_ballot(self, folder, self.db),
        )
