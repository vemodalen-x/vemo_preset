"""Photography study room, from private contact sheet to a user-authored post."""

from datetime import date
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox,
    QGridLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from .cloud import preview
from .coaching import save_text
from .develop import render
from .images import read
from .output import IG, RED
from .ranking import eligible
from .studies import DOCUMENTARY, FASHION, LESSONS, SHOTS, active, role, shot, study_recipe
from .study_tools import (
    SCOPES,
    adopt,
    alternatives,
    apply_tone,
    cut,
    lesson_draft,
    lesson_limit,
    restore_lineup,
    review,
    substitute,
    worksheet,
)
from .widgets import Form, ask, btn, combo, compare, label, panel, pix, row, show_image


def guide_overlay(original, center):
    """Annotate a disposable Qt pixmap. Never touch source or rendered files."""
    result = original.copy()
    w, h = result.width(), result.height()
    painter = QPainter(result)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(QPen(QColor(255, 255, 255, 165), 1, Qt.DashLine))
    for p in (1, 2):
        painter.drawLine(p * w // 3, 0, p * w // 3, h)
        painter.drawLine(0, p * h // 3, w, p * h // 3)
    x, y = round(center[0] * w), round(center[1] * h)
    painter.setBrush(QColor("#ffd194"))
    painter.setPen(QPen(QColor("#191b20"), 2))
    painter.drawEllipse(x - 5, y - 5, 10, 10)
    painter.end()
    return result


class Frame(QPushButton):
    def __init__(self, im, action):
        super().__init__()
        self.picture = pix(im)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(145)
        self.setCursor(Qt.PointingHandCursor)
        self.clicked.connect(lambda _: action())

    def paintEvent(self, e):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#121416"))
        size = self.picture.size().scaled(self.size(), Qt.KeepAspectRatio)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawPixmap(
            (self.width() - size.width()) // 2,
            (self.height() - size.height()) // 2,
            size.width(),
            size.height(),
            self.picture,
        )
        if self.underMouse() or self.hasFocus():
            painter.setPen(QColor("#ffce94"))
            painter.drawRect(self.rect().adjusted(0, 0, -1, -1))
        painter.end()


class Workshop:
    def reset_study_view(self):
        self.lesson_key = self.s["study"].get("key") if active(self.s) else "moment"
        self.cut_count = 6
        self.cut_scope = SCOPES[0]
        self.rule_weight = self.s["study"].get("weight", 35)
        self.trial_amount = 100
        self.show_tone = True
        self.clear_swaps()

    def clear_swaps(self):
        self.swap_history = []
        self.swap_step = 0

    def change_study_view(self, **options):
        recut = any(
            attr in ("lesson_key", "cut_scope", "cut_count", "rule_weight")
            and getattr(self, attr) != value
            for attr, value in options.items()
        )
        if recut and self.swap_history:
            if self.swap_step and not ask(
                self, "重新试排？", "会清除尚未采用的手工换片。取消后可先采用本次试排。"
            ):
                return self.go(9)
            self.clear_swaps()
        for attr, value in options.items():
            setattr(self, attr, value)
        self.go(9)

    def workshop_page(self):
        self.clear_layout(self.special_layout)
        add = self.special_layout.addWidget
        key = self.lesson_key
        lesson = LESSONS[key]
        group = combo([DOCUMENTARY, FASHION], lesson.group)
        keys = [k for k, v in LESSONS.items() if v.group == lesson.group]
        author = combo([LESSONS[k].author for k in keys], lesson.author)
        group.activated.connect(
            lambda _: self.change_study_view(
                lesson_key=next(k for k, v in LESSONS.items() if v.group == group.currentText())
            )
        )
        author.activated.connect(lambda i: self.change_study_view(lesson_key=keys[i]))
        self.status.setText(
            f"  {len(self.photos)} 张素材   /   作品集 {len(self.s['order'])} 张   /   "
            + ("选片练习 · " + active(self.s).title if active(self.s) else "常规评分")
        )
        add(
            row(
                group,
                author,
                None,
                btn(
                    "下一个练习  →",
                    lambda: self.change_study_view(
                        lesson_key=list(LESSONS)[(list(LESSONS).index(key) + 1) % len(LESSONS)]
                    ),
                    "link",
                ),
            )
        )
        hero, body = panel("hero", 16)
        body.addWidget(label(f"学习参考   /   {lesson.work}", "accent"))
        body.addWidget(label(lesson.title, "big"))
        body.addWidget(label(lesson.observation))
        add(hero)
        self.trial = None
        if not self.photos:
            add(label("先拍一组，再来试排", "heading"))
            add(label(" · ".join(lesson.sequence.split()), "chip"))
            add(label("导入照片后，可以比较原片和试色，逐张核对组图。示例项目使用程序生成的插画。"))
            add(row(btn("导入照片", self.import_dir, "primary"), btn("打开示例项目", self.demo), None))
        else:
            self.trial_panel(add, key, lesson)
        add(label("选片时再问自己", "heading"))
        add(label(lesson.question, "chip"))
        add(
            label(
                "Vemo 的教学解读与原创参数。摄影师、图片社及品牌未参与本软件的评分与配方设计。", "muted"
            )
        )
        self.special_layout.addStretch()

    def trial_panel(self, add, key, lesson):
        scope = combo(SCOPES, self.cut_scope)
        sizes = [3, 6, 9, 12]
        count = combo([str(n) + " 张" for n in sizes], str(self.cut_count) + " 张")
        if self.cut_scope == SCOPES[2]:
            count = combo([f"{len(self.s['order'])} 张"])
            count.setEnabled(False)
        color = QCheckBox("试色预览")
        color.setChecked(self.show_tone)
        scope.activated.connect(lambda i: self.change_study_view(cut_scope=SCOPES[i]))
        count.activated.connect(lambda i: self.change_study_view(cut_count=sizes[i]))
        color.clicked.connect(lambda v: self.change_study_view(show_tone=v))
        add(row(label("组图试排", "heading", False), None, scope, count, color))
        changed = set()
        try:
            fresh = cut(self.photos, self.s, key, self.rule_weight, self.cut_count, self.cut_scope)
            if self.swap_history:
                changed = restore_lineup(self.s, fresh, self.swap_history[self.swap_step])
            self.trial = fresh
        except ValueError as error:
            add(label(str(error), "chip"))
            if self.swap_history:
                add(label("手工试排仍保留。请先解决冲突，或重置后重新试排。", "muted"))
                add(btn("重置换片", self.reset_swaps))
            add(btn("前往作品集", lambda: self.go(3)))
            return
        ids = self.trial["ids"]
        if self.swap_history:
            undo = btn("撤销换片", lambda: self.move_swap(-1))
            redo = btn("重做换片", lambda: self.move_swap(1))
            undo.setEnabled(self.swap_step > 0)
            redo.setEnabled(self.swap_step + 1 < len(self.swap_history))
            add(
                row(
                    label(f"手工试排 · 与自动排序相差 {len(changed)} 处", "accent"),
                    None,
                    undo,
                    redo,
                    btn("重置换片", self.reset_swaps),
                )
            )
        if not ids:
            add(label("当前范围没有可用照片。切换到全部候选，或检查照片的排除和暂缓标记。", "chip"))
            return
        if self.cut_scope != SCOPES[2] and len(ids) < self.cut_count:
            add(label(f"可用候选只有 {len(ids)} 张，本次只排实际张数。", "muted"))
        board = QWidget()
        grid = QGridLayout(board)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(9)
        recipe = study_recipe(key, self.trial_amount)
        for i, k in enumerate(ids):
            card, body = panel("tile", 7)
            body.setSpacing(5)
            name, goal = role(lesson, i, len(ids))
            actual, origin = shot(self.s, k)
            sc = self.trial["scores"][k]
            body.addWidget(
                row(
                    label(f"{i + 1:02}   {name}" + ("  ✓" if i in changed else ""), "accent", False),
                    None,
                    label("锁定" if k in self.s["locks"] else f"{sc['total']:.0f} 分", "muted", False),
                )
            )
            try:
                image = read(self.photos[k]["thumb"], 360)
                if self.show_tone:
                    image = render(image, recipe, self.photos[k]["f"])
                frame = Frame(image, lambda n=i: self.frame_info(n))
                frame.setToolTip(Path(self.photos[k]["path"]).name + " · 点击标注景别和查看原图对比")
                frame.setAccessibleName(f"第 {i + 1} 张 · {name} · 查看并标注景别")
                body.addWidget(frame)
            except (ValueError, OSError):
                body.addWidget(label("缩略图不可读，请重新导入。", "muted"))
            body.addWidget(label(f"目标{goal}   /   {origin}{actual}", "muted"))
            grid.addWidget(card, i // 3, i % 3)
        add(board)
        add(
            label(
                "点击照片可比较同场候补、标注景别。试色基于原片缩略图，不含已有修图。采用试排不改调色。",
                "muted",
            )
        )
        add(
            row(
                btn("采用试排与评分", self.accept_cut, "primary"),
                btn("查看组图建议", self.report_cut),
                btn("AI 点评", self.ai_study),
                None,
            )
        )
        if missing := sum("visual" not in p["f"] for p in self.photos.values()):
            add(btn(f"补测 {missing} 张旧照片的结构", self.measure_old))
        saved = self.s.get("study_reviews", {}).get(key)
        if saved:
            add(
                label(
                    "上次 AI 点评 · " + saved["date"] + " · 原片缩略图 " + "、".join(saved["frames"]),
                    "heading",
                )
            )
            if saved["ids"] != ids:
                add(label("当前试排已变化，以下点评来自上次试排。", "accent"))
            for k, v in saved["result"].items():
                add(label(k + "  /  " + v))

    def workshop_side(self, add):
        key = self.lesson_key
        lesson = LESSONS[key]
        add(label("现场练习", "heading"))
        for i, text in enumerate(lesson.shoot, 1):
            add(label(f"0{i}    {text}"))
        add(btn("导出拍摄与复盘清单", self.export_lesson))
        add(label("", "rule"))
        add(label("练习设置", "heading"))
        add(label("选片参考  /  " + " · ".join(lesson.targets), "muted"))
        weight = combo([f"{i}%" for i in (0, 20, 35, 50, 60)], f"{self.rule_weight}%")
        weight.activated.connect(lambda i: self.change_study_view(rule_weight=(0, 20, 35, 50, 60)[i]))
        add(row(label("评分占比"), None, weight))
        add(label(lesson.tone + "   /   本地练习配方", "accent"))
        amounts = [0, 25, 50, 75, 100]
        intensity = combo([f"{n}%" for n in amounts], f"{self.trial_amount}%")
        intensity.activated.connect(
            lambda i: self.change_study_view(trial_amount=amounts[i], show_tone=True)
        )
        add(row(label("试色强度"), None, intensity))
        add(btn("只启用选片规则", self.enable_study))
        if self.s["order"]:
            add(btn("为已有作品应用配方", self.tone_dialog, "primary"))
        if active(self.s):
            add(label("已启用 · " + active(self.s).title, "chip"))
            add(btn("从当前作品写练习帖", self.practice_post))
            add(btn("恢复常规评分", self.disable_study, "link"))
        add(btn("加入选题库", self.save_topic))
        add(label("基于画面统计，不能判断人物关系、动作时机或纪实真实性。", "muted"))

    def enable_study(self):
        self.s["study"] = dict(key=self.lesson_key, weight=self.rule_weight)
        self.s["why"] = {}
        self.save("启用选片练习 · " + LESSONS[self.lesson_key].title)
        if self.photos:
            self.go(1)

    def disable_study(self):
        self.s.update(study={}, why={})
        self.save("恢复项目评分，保留作品与调色")

    def accept_cut(self):
        if not self.trial or not self.trial["ids"]:
            return
        adopt(self.s, self.trial)
        self.clear_swaps()
        self.cut_scope = SCOPES[2]
        self.save("采用试排 · " + active(self.s).title + "，未修改调色", False)
        self.refresh()
        self.go(3)

    def measure_old(self):
        def done(result):
            self.photos = self.db.photos(self.pid)
            self.refresh()
            self.note(f"补测 {result[0]} 张 · {result[1]} 张缓存缺失或损坏")

        self.run("补测缩略图", lambda p, c: self.db.measure_visuals(self.pid, p, c), done)

    def export_lesson(self):
        ids = self.trial["ids"] if self.trial else []
        save_text(
            self,
            "保存练习清单",
            "Vemo-" + LESSONS[self.lesson_key].title + ".md",
            worksheet(self.photos, self.s, self.lesson_key, ids),
        )

    def save_topic(self):
        lesson = LESSONS[self.lesson_key]
        if not any(i["title"] == lesson.topic for i in self.creator["ideas"]):
            self.creator["ideas"].append(
                dict(
                    title=lesson.topic,
                    kind="成长记录",
                    source="研习室 · " + lesson.title,
                    date=date.today().isoformat(),
                )
            )
            self.save("保存摄影练习选题")
        else:
            self.note("选题库已有这个问题")

    def report_cut(self):
        ids = self.trial["ids"]
        lesson = LESSONS[self.lesson_key]
        d = Form(self, "编辑手记 · " + lesson.title, 575, 650)
        d.note(lesson.question, "chip")
        for i, k in enumerate(ids):
            d.note(f"{i + 1:02}　{Path(self.photos[k]['path']).name}", "accent")
            d.note(self.trial["why"][k])
        d.note("待核对", "heading")
        for issue in review(self.photos, self.s, self.lesson_key, ids):
            d.note(issue)
        d.finish("读完了")

    def reset_swaps(self):
        self.clear_swaps()
        self.go(9)

    def move_swap(self, step):
        target = self.swap_step + step
        if 0 <= target < len(self.swap_history):
            self.swap_step = target
            self.go(9)

    def compare_choices(self, i, choices):
        d = Form(self, "同场候补 · 画面取舍", 945, 640)
        lesson = LESSONS[self.lesson_key]
        d.note(lesson.question, "chip")
        shown = [(self.trial["ids"][i], "当前画面"), *choices]
        cards = []
        pairs = []
        names = []
        for j, (k, origin) in enumerate(shown):
            name = Path(self.photos[k]["path"]).name
            names.append(f"{'ABC'[j]}   {name}")
            card, body = panel("tile", 8)
            body.addWidget(label(f"{'ABC'[j]}   {origin}", "accent"))
            thumb = read(self.photos[k]["thumb"], 900)
            pairs.append((names[-1], thumb))
            photo = label("")
            show_image(photo, thumb, 245, 275)
            body.addWidget(photo)
            body.addWidget(label(name))
            actual, source = shot(self.s, k)
            f = self.photos[k]["f"]
            body.addWidget(
                label(
                    f"{source}{actual}   ·   留白 {f['empty']:.0%}   ·   亮度 {f['brightness']}",
                    "muted",
                )
            )
            cards.append(card)
        d.form.addRow(row(*cards))
        d.form.addRow(btn("同步放大原片预览", lambda: compare(d, pairs, "核对动作、视线和边缘")))
        chosen = d.field("留下哪张", combo(names))
        d.note("仅替换试排中的这一格，不会标记或排除其他照片。采用试排后才写入项目。")
        if d.finish("更新试排") and chosen.currentIndex():
            k = shown[chosen.currentIndex()][0]
            previous = tuple(self.trial["ids"])
            substitute(self.s, self.trial, i, k)
            if not self.swap_history:
                self.swap_history.append(previous)
            del self.swap_history[self.swap_step + 1 :]
            self.swap_history.append(tuple(self.trial["ids"]))
            self.swap_step += 1
            self.go(9)

    def frame_info(self, i):
        k = self.trial["ids"][i]
        lesson = LESSONS[self.lesson_key]
        d = Form(self, f"画面 {i + 1:02} · " + Path(self.photos[k]["path"]).name, 715, 700)
        original = read(self.photos[k]["thumb"], 850)
        image = render(original, study_recipe(self.lesson_key, self.trial_amount), self.photos[k]["f"])
        pair = [("原图预览", original), (f"{lesson.tone} · {self.trial_amount}%", image)]
        views = []
        plain = []
        for caption, im in pair:
            holder, box = panel("tile", 8)
            box.addWidget(label(caption, "accent"))
            image_label = label("")
            show_image(image_label, im, 272, 222)
            plain.append((image_label, image_label.pixmap()))
            box.addWidget(image_label)
            views.append(holder)
        d.form.addRow(row(*views))
        guides = QCheckBox("三分线和原图纹理重心")

        def toggle(value):
            for holder, base in plain:
                holder.setPixmap(guide_overlay(base, self.photos[k]["f"]["center"]) if value else base)

        guides.clicked.connect(toggle)
        d.form.addRow(
            row(guides, None, btn("同步放大两张预览", lambda: compare(d, pair, "原片缩略图与练习配方")))
        )
        d.note("黄点表示原图纹理重心，可能落在背景。辅助线只在这里显示。")
        choices = alternatives(self.photos, self.s, self.trial, i)
        if choices:
            d.form.addRow(
                btn(
                    "比较同场候补与换片",
                    lambda: (d.reject(), self.compare_choices(i, choices)),
                    "primary",
                )
            )
        else:
            d.note("该位置已锁定。" if k in self.s["locks"] else "当前范围没有其他同场候补。")
        d.note(self.trial["why"][k], "accent")
        scores = self.trial["scores"][k]
        for reason in scores["reasons"]:
            d.note(reason)
        d.note(lesson.question, "chip")
        size = d.field("手工景别", combo(["未标注", *SHOTS], self.edit(k).get("shot")))
        d.note("手工标注优先于 AI。保存后评分会更新，保留手工试排和作品集顺序。")
        if d.finish("保存景别"):
            self.mark_shot([k], size.currentText())

    def mark_shot(self, keys, size):
        for k in keys:
            if size in SHOTS:
                self.s["edits"].setdefault(k, {})["shot"] = size
            elif k in self.s["edits"]:
                self.s["edits"][k].pop("shot", None)
        self.save("手工标注景别")

    def shot_control(self, k):
        field = combo(["未标注", *SHOTS], self.edit(k).get("shot"))
        field.activated.connect(lambda i: self.mark_shot(self.selected(), field.currentText()))
        return row(label("手工景别"), None, field)

    def tone_dialog(self):
        ids = self.s["order"]
        if not ids:
            return self.inform("请先采用试排或手动添加作品")
        key = self.lesson_key
        lesson = LESSONS[key]
        d = Form(self, "为作品集应用练习配方", 555, 520)
        d.note(f"{lesson.title}  /  {lesson.tone}  ·  强度 {self.trial_amount}%", "accent")
        d.note(
            f"仅对已有作品集的 {len(ids)} 张生效。未采用的试排不会写入。回传片始终跳过，原片与现有 XMP 保持不变。",
            "chip",
        )
        d.note("以下为作品集当前顺序。已单独调色的照片默认保留。")
        for i, k in enumerate(ids):
            status = (
                "保留回传"
                if self.edit(k).get("return")
                else "已有配方"
                if self.edit(k).get("recipe")
                else "可应用"
            )
            d.note(f"{i + 1:02}   {status}   {Path(self.photos[k]['path']).name}")
        overwrite = d.field("覆盖已有单张本地配方", QCheckBox())
        if d.finish("应用并保存版本"):
            changed = apply_tone(self.s, ids, key, self.trial_amount, overwrite.isChecked())
            if not changed:
                return self.inform("全部作品已有独立配方或外部回传。本次没有改动。")
            self.save(f"应用 {lesson.tone} · {changed} 张，跳过 {len(ids) - changed} 张", False)
            self.go(3)

    def practice_post(self):
        lesson = active(self.s)
        order = self.s["order"]
        allowed = [k for k in order if eligible(self.s, k)]
        if not lesson or not allowed:
            return self.inform("请先启用练习，并加入至少一张未排除、未暂缓的作品。")
        key = f"practice/{self.pid}/{self.s['study']['key']}"
        saved = self.db.cache(key) or {}
        d = Form(self, "完成一篇摄影练习帖", 630, 730)
        d.note(lesson.title + " · 只保存本地草稿，正文默认锁定。", "accent")
        d.note(lesson.question, "chip")
        platform = d.field("平台", combo([RED, IG], saved.get("platform", RED)))
        maximum = lesson_limit(platform.currentText())
        selected = saved.get("ids", allowed[:maximum])
        if saved:
            current = [k for k in allowed if k in selected]
            if current != selected or saved["versions"] != [self.edit_signature(k) for k in current]:
                selected = []
                d.note(
                    "暂存对应的照片、顺序或版本已变。已保留观察文字，请重新勾选并核对图文。", "accent"
                )
            else:
                d.note("已恢复上次暂存的观察和选图。", "accent")
        elif len(allowed) > maximum:
            d.note(
                f"有 {len(allowed)} 张可用，已预选前 {maximum} 张。可取消勾选后换入其他照片。", "accent"
            )

        choices = QListWidget()
        choices.setIconSize(QSize(54, 44))
        choices.setFixedHeight(188)
        for i, k in enumerate(order, 1):
            p = self.photos[k]
            item = QListWidgetItem(QIcon(p["thumb"]), f"{i:02}  {Path(p['path']).name}")
            if k not in allowed:
                item.setText(item.text() + "  ·  " + self.edit(k)["flag"])
                item.setFlags(Qt.NoItemFlags)
            else:
                item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            item.setCheckState(Qt.Checked if k in selected else Qt.Unchecked)
            choices.addItem(item)
        d.field("按作品顺序选图", choices)
        count = d.note("", "accent")
        body = d.field("我的观察", saved.get("body", ""), True)
        body.setFixedHeight(106)
        d.note(
            "仅在当前项目和练习下自动暂存。取消后可续写，清空文字即可删除暂存。发布前请核对照片和署名授权。"
        )

        def ids():
            return [k for i, k in enumerate(order) if choices.item(i).checkState() == Qt.Checked]

        def status():
            n = len(ids())
            limit = lesson_limit(platform.currentText())
            text = (
                "请至少选择一张" if not n else f"请再减 {n - limit} 张" if n > limit else "第一张为封面"
            )
            count.setText(f"已选 {n} / {limit} 张  ·  {text}")

        def autosave():
            value = {}
            if body.toPlainText().strip():
                keys = ids()
                value = dict(
                    platform=platform.currentText(),
                    body=body.toPlainText(),
                    ids=keys,
                    versions=[self.edit_signature(k) for k in keys],
                )
            self.db.cache(key, value)

        def build():
            name = platform.currentText()
            return lesson_draft(
                self.s,
                name,
                body.toPlainText(),
                self.edit_signature,
                self.setting("account") if name == IG else "",
                ids=ids(),
            )

        timer = QTimer(d)
        timer.setSingleShot(True)
        timer.timeout.connect(autosave)
        body.textChanged.connect(lambda: timer.start(400))
        for changed in (platform.currentIndexChanged, choices.itemChanged):
            changed.connect(status)
            changed.connect(lambda *_: timer.start(400))
        status()
        try:
            draft = d.collect("起草并核对", build)
        finally:
            timer.stop()
            autosave()
        if draft:
            self.open_draft(draft)
            self.db.cache(key, {})

    def ai_study(self):
        key = self.lesson_key
        lesson = LESSONS[key]
        ids = self.trial["ids"][:]
        d = Form(self, "授权一次 AI 组图点评", 630, 720)
        d.note(
            self.setting("origin")
            + " · 仅上传勾选的原片缩略图、画面序号和下方练习内容。单次请求可能产生费用，不发送其他图片、文件名、客户记录或拍摄元数据。"
        )
        d.note(lesson.title + "\n" + lesson.question, "chip")
        options = []
        for i, k in enumerate(ids):
            select = QCheckBox(f"{i + 1:02}   同意上传")
            image = read(self.photos[k]["thumb"], 720)
            thumb = label("")
            show_image(thumb, image, 180, 135)
            d.form.addRow(row(thumb, select, None))
            options.append((select, image))
        if not d.finish("授权发送勾选图片"):
            return
        images = {
            str(i + 1): preview(im) for i, (select, im) in enumerate(options) if select.isChecked()
        }
        if not 1 <= len(images) <= 6:
            return self.inform("可选择 1 到 6 张有权上传的画面")
        fields = ["画面依据", "组图取舍", "补拍建议"]

        def done(result):
            self.s.setdefault("study_reviews", {})[key] = dict(
                ids=ids, frames=list(images), result=result, date=date.today().isoformat()
            )
            self.save("AI 练习点评")
            self.inform("\n\n".join(k + " · " + v for k, v in result.items()), "AI 点评 · 请自行复核")

        self.run(
            "分析练习组图",
            lambda p, c: self.ai().query(
                "study", dict(练习=lesson.title, 问题=lesson.question), fields, images, c
            ),
            done,
        )
