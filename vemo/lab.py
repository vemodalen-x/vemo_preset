"""The private library, public reading list and local review workflow."""

from collections import Counter
from pathlib import Path
from statistics import median

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QFileDialog, QLineEdit, QListWidget, QMessageBox

from .ballot_ui import BlindReview
from .blind import BENCHMARK, Ballot, make_deck
from .develop import render
from .feedback import differences, eligible, finish_recipe, record, signature, theme_name
from .fieldnotes import STUDIES, find_studies
from .images import read
from .lookbook import build_index, filter_index
from .paired import PAIRS, combine, is_linked, update_benchmark
from .regions import FaceDialog
from .taste import (
    SCENES,
    SIDES,
    detector,
    face_regions,
    learn,
    match_pairs,
    predict_photo,
    recommended,
    scene,
)
from .util import check_cancel
from .widgets import Form, btn, combo, compare, label, num, row, show_image

PROFILE = "taste-profile-v1"
GALLERY = "private-gallery-v1"
VOTES = "blind-decisions-v1"


def store_choices(db, key, reports, frames=()):
    votes = db.cache(VOTES) or {}
    previous = votes.get(key, [])
    votes[key] = [
        record(r, frames[i] if i < len(frames) else {}, previous[i] if i < len(previous) else {})
        for i, r in enumerate(reports)
    ]
    db.cache(VOTES, votes)


def open_ballot(parent, folder, db):
    def save(key, rows):
        if db and ballot.benchmark:
            update_benchmark(db, key, rows)
        elif db:
            store_choices(db, key, rows, ballot.frames)

    try:
        ballot = Ballot(folder)
        independent = ballot.benchmark and not is_linked(db, ballot.key)
        dialog = BlindReview(parent, ballot, None if independent else save)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, IndexError) as e:
        QMessageBox.warning(parent, "盲选包无法打开", str(e))
        return 1
    dialog.exec()
    dialog.deleteLater()
    return 0


def show_preferences(parent, votes):
    d = Form(parent, "我的盲选偏好", 740, 670)
    d.note("只比较你在同一画面中选中的版本和另外两版。评选表达相对偏好，不代表成片已经满意。")
    for theme in dict.fromkeys(v.get("theme", "") for v in votes):
        group = [v for v in votes if v.get("theme", "") == theme]
        active = [v for v in group if v["style"] in SIDES]
        tally = Counter(v["style"] for v in active)
        d.note(
            f"{theme or '未分类'}    /    有效 {len(active)} 张    ·    都不选 {len(group) - len(active)} 张",
            "accent",
        )
        d.note("     ".join(f"{s}   {tally[s]}" for s in SIDES), "")
        for light in SCENES:
            group_light = [v for v in active if v["scene"] == light]
            if group_light:
                d.note(
                    f"{light}    ·    {len(group_light)} 票    →    {recommended(group_light, light)}"
                )
        cols = differences(active)

        def describe(values):
            return f"{median(values):+.1f}（{len(values)} 张）" if len(values) >= 3 else "样本不足"

        d.note(f"中间调差值   {describe(cols[1])}     面部亮度差值   {describe(cols[3])}", "")
        paired = [v for v in active if v.get("control") in BENCHMARK]
        if paired:
            counts = Counter(v["control"] for v in paired)
            d.note(
                f"同图对照 {len(paired)} 张    /    "
                + "    ".join(f"{s} {counts[s]}" for s in BENCHMARK),
                "accent",
            )
            change = [v["change"][3] for v in paired if len(v.get("change", ())) >= 4]
            d.note("第二轮所选与第一轮所选的面部亮度差    " + describe(change))
    d.note(
        "以上为同图差值的中位数，正数表示更亮。中间调用灰度，面部用 Lab 亮度，各自按 0–255 计。不同构图和光线可能影响结果。调色只使用部分差值。"
    )
    d.finish("关闭", cancel=False)
    d.deleteLater()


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
    def preference_rows(self):
        return combine(self.db.cache(VOTES) or {}, self.db.cache(PAIRS) or {})

    def taste_lab(self):
        data = self.db.cache(PROFILE)
        gallery = self.db.cache(GALLERY)
        votes = self.preference_rows()
        d = Form(self, "审美实验室   /   3.0.2", 802, 725)
        d.note("01    参考与观察", "accent")
        d.form.addRow(
            row(
                btn(f"摄影与杂志 · {len(STUDIES)}", lambda: fieldnotes(d)),
                btn(
                    "我的样片 · " + str(len(gallery["rows"]) if gallery else 0),
                    lambda: lookbook(d, gallery) if gallery else execute(self.index_photos),
                ),
                btn("重建索引", lambda: execute(self.index_photos)),
                btn(
                    "我的偏好",
                    lambda: show_preferences(d, votes)
                    if votes
                    else self.inform("完成盲选并揭晓后即可查看。"),
                ),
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
        depth = num(70)
        d.form.addRow(
            row(
                style,
                label("强度 %", wrap=False),
                strength,
                label("影调层次 %", wrap=False),
                depth,
                None,
            )
        )
        theme = theme_name(self.s["theme"])
        scoped = eligible(votes, theme)
        matched = sum("control" in v for v in scoped)
        paired = QCheckBox(f"参考第二轮光色（{matched} 张）")
        paired.setChecked(matched >= 3)
        paired.setToolTip("同一系列至少需要三张有效同图对照，按盲选偏好并启用影调层次时生效。")

        def enable_paired(*_):
            paired.setEnabled(bool(matched >= 3 and style.currentIndex() == 0 and depth.value()))

        style.currentIndexChanged.connect(enable_paired)
        depth.valueChanged.connect(enable_paired)
        enable_paired()
        clarity = num(55)
        cinema = num(60 if theme == "复古港风" else 28)
        d.form.addRow(row(label("通透 %"), clarity, label("电影氛围 %"), cinema, None, paired))
        d.note("通透控制局部明暗。电影氛围调整冷暖与背景浓度。双轮模式单独处理背景与人脸。")

        def settings():
            return dict(
                paired=paired.isEnabled() and paired.isChecked(),
                clarity=clarity.value(),
                cinema=cinema.value(),
            )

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
                lambda: self.personalize(
                    available,
                    data,
                    style.currentText(),
                    strength.value(),
                    votes,
                    depth=depth.value(),
                    **settings(),
                )
            ),
        )
        create = btn(
            "制作三版盲选包",
            lambda: execute(
                lambda: self.blind_render(
                    available, data, strength.value(), depth.value(), clarity.value(), cinema.value()
                )
            ),
        )
        for button in [apply, create]:
            button.setEnabled(bool(data and available))
        preview = btn(
            "影调对照",
            lambda: execute(
                lambda: self.preview_light(
                    available[0],
                    data,
                    style.currentText(),
                    strength.value(),
                    depth.value(),
                    scoped,
                    settings(),
                )
            ),
            "primary",
        )
        preview.setEnabled(bool(data and len(available) == 1 and len(ids) == 1))
        d.form.addRow(
            row(preview, apply, create, btn("打开盲选包", lambda: execute(self.browse_ballot)))
        )
        d.note(
            f"{theme}   /   参考 {len(scoped)} 票，共 {len(votes)} 条记录。按系列和明暗推荐，平票或无票使用个人版。"
        )
        if scoped:
            d.note("   ·   ".join(f"{light} → {recommended(scoped, light)}" for light in SCENES))

        def execute(fn):
            d.accept()
            fn()

        d.finish("关闭", cancel=False)
        d.deleteLater()

    def preview_light(self, k, data, style, strength, depth, votes, settings):
        photo = self.photos[k]

        def work(p, c):
            pred = self.predict_for(k, data, detector())
            source = read(photo["path"], 1800)
            baseline = finish_recipe(pred, style, strength, depth, votes)
            target = finish_recipe(pred, style, strength, depth, votes, **settings)
            return [
                ("原片预览", source),
                ("仅基础调色", render(source, baseline, photo["f"], c)),
                ("当前设置", render(source, target, photo["f"], c)),
            ]

        self.run(
            "比较影调",
            work,
            lambda views: compare(self, views, "影调对照    /    同一取景，滚轮同步放大"),
        )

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
        prefs = value["learned"]
        auto = prefs.get("automatic", False)
        votes = self.preference_rows() if auto else []
        self.personalize(
            available,
            data,
            "按盲选偏好" if auto else prefs["style"],
            value["amount"],
            votes,
            value.get("protect", True),
            prefs.get("tone", {}).get("depth", 0),
            paired=prefs.get("paired", False),
            **prefs.get("light", {}),
        )

    def personalize(self, ids, data, style, strength, votes, protect=True, depth=70, **settings):
        scoped = eligible(votes, self.s["theme"])

        def work(p, c):
            results = {}
            model = detector()
            for i, k in enumerate(ids):
                check_cancel(c)
                p(i, len(ids), "估计场景调色")
                prediction = self.predict_for(k, data, model)
                results[k] = finish_recipe(prediction, style, strength, depth, scoped, **settings)
                results[k]["protect"] = protect
            check_cancel(c)
            return results

        def done(results):
            for k, value in results.items():
                self.s["edits"].setdefault(k, {})["recipe"] = value
            self.save("应用个人调色")
            self.go(2)

        self.run("应用个人调色", work, done)

    def blind_render(self, ids, data, strength, depth=70, clarity=0, cinema=0):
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
                images = {
                    s: render(
                        im,
                        finish_recipe(
                            prediction, s, strength, depth, [], clarity=clarity, cinema=cinema
                        ),
                        photo["f"],
                        c,
                    )
                    for s in SIDES
                }
                tones = {s: signature(image, prediction["regions"]) for s, image in images.items()}
                yield dict(
                    series=self.s["theme"], scene=prediction["scene"], images=images, tones=tones
                )

        self.run(
            "本地盲选小样",
            lambda p, c: make_deck(path, frames(p, c), c),
            lambda folder: open_ballot(self, folder, self.db),
        )
