import os
import sys
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .coaching import Coaching
from .connections import Connections
from .develop import develop
from .editing import Editing
from .example import sample
from .images import read
from .lab import Lab, open_ballot
from .publish import Ledger
from .ranking import DIMS, WEIGHTS, choose, eligible, preferred_opener, ranked
from .review import OpenerReview
from .store import Library
from .studies import active
from .studio import Studio
from .util import check_cancel, uid
from .widgets import (
    STYLE,
    Form,
    Wall,
    Worker,
    ask,
    btn,
    combo,
    compare,
    filmstrip,
    label,
    num,
    panel,
    row,
    scroll,
)
from .workshop import Workshop

TABS = [
    "照片库",
    "智能选片",
    "调色与精修",
    "作品集",
    "平台发布",
    "品牌与获客",
    "今日计划",
    "内容工厂",
    "增长复盘",
    "摄影研习室",
]


def logo():
    im = QPixmap(96, 96)
    im.fill(Qt.transparent)
    p = QPainter(im)
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(48, 48)
    p.setPen(QPen(QColor("#ffd095"), 7, Qt.SolidLine, Qt.RoundCap))
    for i in range(6):
        p.drawLine(-25, -27, 19, -14)
        p.rotate(60)
    p.end()
    return QIcon(im)


class Main(QMainWindow, Editing, Connections, Studio, Coaching, Workshop, Lab):
    def __init__(self, root=None, config=None):
        super().__init__()
        self.setWindowTitle("Vemo Studio  3.0.1   /   摄影创作者工作台")
        self.setWindowIcon(logo())
        self.resize(1440, 900)
        self.setMinimumSize(1050, 660)
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1440, screen.width() - 20), min(900, screen.height() - 42))
        self.config = config if config is not None else QSettings("VemoPreset", "Studio")
        self.db = Library(
            root
            or self.config.value("library", "")
            or QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation)
        )
        self.ledger = Ledger(self.db.db)
        self.pid = self.config.value("project", "")
        if self.pid not in self.db.projects():
            self.pid = next(iter(self.db.projects()))
        self.worker = None
        self.page = 0
        self.nav = []
        self.current = ""
        self.pick_count = 9
        self.redo = []
        self.ticket = None
        self.make_layout()
        self.load()
        if self.creator["profile"]:
            self.go(6)
        for key, action in [
            ("Ctrl+Z", self.undo),
            ("Ctrl+Y", self.redo_edit),
            ("Space", self.inspect),
            ("P", lambda: self.modify("flag", "保留")),
            ("X", lambda: self.modify("flag", "排除")),
            ("L", self.lock),
        ]:
            QShortcut(QKeySequence(key), self, activated=action)
        for i in range(6):
            QShortcut(QKeySequence(str(i)), self, activated=lambda i=i: self.modify("stars", i))

    def make_layout(self):
        base = QWidget()
        self.setCentralWidget(base)
        layout = QVBoxLayout(base)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.columns = QHBoxLayout()
        self.columns.setSpacing(1)
        layout.addLayout(self.columns, 1)
        left, layout_box = panel()
        left.setFixedWidth(200)
        layout_box.setSpacing(5)
        left_scroll = scroll(left)
        left_scroll.setFixedWidth(210)
        self.columns.addWidget(left_scroll)
        mark = label("")
        mark.setPixmap(self.windowIcon().pixmap(30, 30))
        layout_box.addWidget(row(mark, label("VEMO", "logo"), None))
        layout_box.addWidget(label("STUDIO   /   创作工作台", "muted"))
        layout_box.addSpacing(16)
        layout_box.addWidget(row(label("项目与系列", "muted"), None, btn("＋", self.create_project)))
        self.projects = combo([])
        self.projects.setMinimumWidth(20)
        self.projects.setSizeAdjustPolicy(
            self.projects.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.projects.activated.connect(self.switch)
        layout_box.addWidget(self.projects)
        layout_box.addWidget(btn("审美实验室", self.taste_lab, "primary"))
        self.nav = [None] * len(TABS)
        for heading, indices in [("创作与运营", [9, 6, 7, 8]), ("摄影与发布", range(6))]:
            layout_box.addSpacing(8)
            layout_box.addWidget(label(heading, "muted"))
            for i in indices:
                prefix = {6: "◷", 7: "✦", 8: "↗", 9: "◈"}.get(i, f"0{i + 1}")
                b = btn(f"{prefix}    {TABS[i]}", lambda i=i: self.go(i), "nav")
                b.setCheckable(True)
                self.nav[i] = b
                layout_box.addWidget(b)
        layout_box.addStretch()
        layout_box.addWidget(btn("历史版本", self.revisions))
        layout_box.addWidget(row(btn("备份", self.backup), btn("恢复", self.restore_backup)))
        layout_box.addWidget(btn("连接与设置", self.connections))
        center = QWidget()
        col = QVBoxLayout(center)
        col.setContentsMargins(16, 16, 16, 8)
        col.setSpacing(12)
        self.columns.addWidget(center, 1)
        self.heading = label("", "heading", False)
        self.status = label("", "muted", False)
        self.import_btn = btn("＋ 导入照片", self.import_dir, "primary")
        col.addWidget(row(self.heading, None, btn("风格参考", self.style_form), self.import_btn))
        self.filters = combo(
            [
                "全部照片",
                "已选作品",
                "候补",
                "已锁定",
                "近似与连拍",
                "保留",
                "暂缓",
                "排除",
                "待复核",
                "已授权",
            ]
        )
        self.groups = combo(["所有场景"])
        self.groups.setMaximumWidth(162)
        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索文件名、标签")
        self.search.setClearButtonEnabled(True)
        self.cols = num(3, 2, 7)
        self.cols.setPrefix("列 ")
        self.tools = row(self.filters, self.groups, self.search, self.cols)
        self.filters.currentIndexChanged.connect(self.populate)
        self.groups.currentIndexChanged.connect(self.populate)
        self.search.textChanged.connect(self.populate)
        self.cols.valueChanged.connect(self.resize_grid)
        col.addWidget(self.tools)
        self.tabs = QStackedWidget()
        col.addWidget(self.tabs, 1)
        self.wall = Wall()
        self.wall.itemSelectionChanged.connect(self.selection)
        self.wall.itemDoubleClicked.connect(lambda _: self.inspect())
        self.wall.dropped.connect(self.import_dir)
        self.wall.moved.connect(self.reorder)
        self.tabs.addWidget(self.wall)
        empty, e = panel("base", 26)
        e.addStretch()
        e.addWidget(filmstrip())
        e.addSpacing(12)
        self.welcome = label("从一组照片开始", "big")
        e.addWidget(self.welcome)
        e.addWidget(
            label(
                "导入一个文件夹，挑出值得保留的瞬间。\n本地读取 RAW、JPEG 和 TIFF，原片始终保留。",
                "muted",
            )
        )
        e.addSpacing(18)
        e.addWidget(
            row(
                btn("导入照片，帮我选片", self.import_dir, "primary"),
                btn("打开示例项目", self.demo),
                None,
            )
        )
        e.addWidget(btn("从账号定位与 30 天成长计划开始  →", lambda: self.go(6), "link"))
        e.addStretch()
        self.tabs.addWidget(empty)
        self.special, self.special_layout = panel("base", 4)
        self.special_scroll = scroll(self.special)
        self.tabs.addWidget(self.special_scroll)
        self.addButton = btn("加入作品", self.add_selected)
        self.bottom = row(
            btn("大图对比", self.inspect),
            btn("保留 P", lambda: self.modify("flag", "保留")),
            btn("排除 X", lambda: self.modify("flag", "排除")),
            None,
            self.addButton,
        )
        col.addWidget(self.bottom)
        self.right, self.r = panel("panel", 16)
        side = scroll(self.right)
        side.setFixedWidth(308)
        self.columns.addWidget(side)
        foot, fl = panel("bar", 6)
        self.feedback = label("", "muted", False)
        fl.addWidget(
            row(self.status, None, self.feedback, btn("撤销", self.undo), btn("重做", self.redo_edit))
        )
        layout.addWidget(foot)

    def inform(self, msg, title="Vemo Preset"):
        m = QMessageBox(self)
        m.setTextFormat(Qt.PlainText)
        m.setWindowTitle(title)
        m.setText(str(msg)[:2500])
        m.exec()

    def note(self, msg):
        self.feedback.setText(str(msg)[:44])

    def run(self, title, work, done):
        if self.worker:
            return
        self.done = done
        self.progress = QProgressDialog(title, "停止", 0, 0, self)
        self.progress.setWindowTitle("Vemo Preset")
        self.progress.setMinimumWidth(390)
        self.progress.setWindowModality(Qt.ApplicationModal)
        self.progress.setAutoClose(False)
        self.progress.setAutoReset(False)
        self.worker = Worker(work)
        self.progress.canceled.connect(self.stop_work)
        self.worker.changed.connect(self.progress_update)
        self.worker.finished.connect(self.finish_job)
        self.progress.show()
        self.worker.start()

    def stop_work(self):
        if self.worker:
            self.worker.requestInterruption()
            self.progress.setLabelText("正在停止…")
            self.progress.show()

    def progress_update(self, n, total, desc):
        if self.worker:
            self.progress.setMaximum(total)
            self.progress.setValue(n)
            self.progress.setLabelText(str(desc)[:80])

    def finish_job(self):
        job = self.worker
        self.worker = None
        self.progress.close()
        self.progress.deleteLater()
        job.deleteLater()
        if job.error:
            self.load()
            if isinstance(job.error, InterruptedError):
                self.note(job.error)
            else:
                self.inform(job.error, "任务未完成")
        else:
            self.done(job.value)

    def closeEvent(self, e):
        if self.worker:
            self.stop_work()
            e.ignore()
        else:
            if hasattr(self, "pool"):
                self.pool.clear()
                self.pool.waitForDone()
            super().closeEvent(e)

    def load(self):
        # A scan may have repaired some thumbnails even if the user stopped it.
        self.wall.itemDelegate().cache.clear()
        self.s = self.db.state(self.pid)
        self.reset_study_view()
        self.photos = self.db.photos(self.pid)
        self.config.setValue("project", self.pid)
        self.projects.clear()
        for pid, t in self.db.projects().items():
            self.projects.addItem(t, pid)
        self.projects.setCurrentIndex(self.projects.findData(self.pid))
        self.refresh()

    def refresh(self):
        self.scores = ranked(self.photos, self.s)
        self.covers = (
            self.scores
            if self.s["purpose"] == "小红书封面"
            else ranked(self.photos, self.s, "小红书封面")
        )
        group = self.groups.currentText()
        self.groups.blockSignals(True)
        self.groups.clear()
        self.groups.addItems(["所有场景"] + sorted({self.group(k) for k in self.photos}))
        self.groups.setCurrentText(group)
        self.groups.blockSignals(False)
        self.populate()

    def save(self, label_, reload=True):
        self.db.save(self.pid, self.s, label_)
        self.redo.clear()
        self.note("已保存 · " + label_)
        if reload:
            self.refresh()

    def switch(self, i):
        self.pid = self.projects.itemData(i)
        self.redo.clear()
        self.current = ""
        self.load()
        self.go(0)

    def create_project(self):
        t, ok = QInputDialog.getText(self, "新建项目或系列", "名称")
        if ok and t.strip():
            self.pid = self.db.new(t.strip())
            self.redo.clear()
            self.load()
            self.go(0)

    def undo(self):
        if self.page == 9 and self.swap_history:
            return self.move_swap(-1)
        with self.db.connection() as con:
            head = con.execute("SELECT head FROM projects WHERE id=?", (self.pid,)).fetchone()[0]
        if self.db.restore(self.pid):
            self.redo.append(head)
            self.load()
            self.note("已撤销本地编辑 · 不影响发布或文件")
        else:
            self.note("已经是最初版本")

    def redo_edit(self):
        if self.page == 9 and self.swap_history:
            return self.move_swap(1)
        if self.redo:
            self.db.restore(self.pid, self.redo.pop())
            self.load()

    def revisions(self):
        items = {f"v{v}   {t}   {title}": v for v, t, title in self.db.history(self.pid)}
        resp, ok = QInputDialog.getItem(
            self, "历史版本", "恢复本地编辑，不会撤回发布或删除导出", list(items), 0, False
        )
        if ok:
            self.db.restore(self.pid, items[resp])
            self.redo.clear()
            self.load()

    def restore_backup(self):
        import shutil

        folder = QFileDialog.getExistingDirectory(self, "选择自己的 Vemo 备份文件夹")
        if not folder:
            return
        source = Path(folder)
        if not all(
            (source / k).exists() for k in ("VemoBackup.txt", "studio.sqlite", "versions", "thumbs")
        ):
            return self.inform("备份不完整")
        if not ask(
            self,
            "从备份恢复到新资料库？",
            "请只选择您自己的可信备份。当前资料库不会被删除。原片需单独保留。旧备份可能缺少后续发布记录，重新发布前须核对账号。",
        ):
            return
        dest = self.db.root.parent / ("Vemo-restored-" + uid()[:10])

        def restore(p, c):
            shutil.copytree(source, dest)
            return Library(dest)

        def restored(db):
            self.db = db
            self.config.setValue("library", str(dest))
            self.ledger = Ledger(db.db)
            self.pid = next(iter(db.projects()))
            self.redo.clear()
            self.load()
            self.go(0)
            self.note("已恢复到 " + str(dest))

        self.run("恢复到独立资料库", restore, restored)

    def backup(self):
        folder = QFileDialog.getExistingDirectory(self, "备份工作台（不含原片、密钥和外部任务目录）")
        if folder:
            self.run(
                "备份资料库",
                lambda p, c: self.db.backup(folder),
                lambda dest: self.inform(f"已保存到 {dest}"),
            )

    def demo(self):
        root = self.db.root.parent / ("Vemo-Sample-" + uid()[:6])
        self.pid = self.db.new("示例 · 三个时刻")
        self.redo.clear()
        self.load()
        self.run("生成示例插画", lambda p, c: self.db.scan(self.pid, sample(root), p, c), self.imported)

    def import_dir(self, path=None):
        folder = path or QFileDialog.getExistingDirectory(self, "照片在哪里？")
        if not folder:
            return
        if not Path(folder).is_dir():
            return self.inform("请拖入文件夹")
        if not self.photos:
            d = Form(self, "开始选片", 470, 330)
            d.note(str(folder))
            d.field("想做什么作品？", combo(WEIGHTS, self.s["purpose"]))
            w = d.field("喜欢哪种风格？", self.s["theme"])
            d.note("试试「复古港风」「小清新」或「自然人像」。稍后可添加参考网格。")
            if not d.finish("开始导入"):
                return
            self.s.update(purpose=list(d.values().values())[0], theme=w.text().strip() or "自然人像")
            self.use_theme()
            self.save("项目目标", False)
        self.run("扫描目录", lambda p, c: self.db.scan(self.pid, folder, p, c), self.imported)

    def imported(self, result):
        added, dup, pairs, errors = result
        self.load()
        self.go(0)
        self.note(f"新增 {added} · 跳过重复 {dup} · 配对 {pairs}")
        if errors:
            self.inform("以下文件无法读取，可检查格式后重新扫描\n" + "\n".join(errors[:12]))

    def go(self, index):
        self.page = index
        self.special_scroll.verticalScrollBar().setValue(0)
        self.filters.setCurrentIndex(0)
        self.groups.setCurrentIndex(0)
        self.search.clear()
        self.populate()

    def group(self, k):
        return self.edit(k).get("group") or self.photos[k]["scene"]

    def edit(self, k):
        return self.s["edits"].get(k, {})

    def selected(self):
        return [
            self.wall.item(i).data(Qt.UserRole)
            for i in sorted(m.row() for m in self.wall.selectedIndexes())
        ]

    def populate(self, *_):
        if not hasattr(self, "s"):
            return
        for i, b in enumerate(self.nav):
            b.setChecked(i == self.page)
        self.heading.setText(
            TABS[self.page] + ("  /  示例" if self.projects.currentText().startswith("示例") else "")
        )
        show = self.page < 3 and bool(self.photos)
        self.tools.setVisible(show)
        self.bottom.setVisible(show or self.page == 3)
        self.addButton.setText("从候补添加" if self.page == 3 else "加入作品")
        if self.page != 3:
            self.wall.setToolTip("按住 Ctrl 多选，空格放大，P 保留，X 排除，L 锁定")
        else:
            self.wall.setToolTip("拖动调整顺序，锁定的照片保留原位")
        if self.page >= 4:
            self.tabs.setCurrentIndex(2)
            if self.page == 9:
                self.workshop_page()
            elif self.page >= 6:
                self.creator_page()
            else:
                self.dashboard()
            self.inspector()
            return
        self.tabs.setCurrentIndex(0 if self.photos or self.page == 3 else 1)
        old = set(self.selected())
        self.wall.blockSignals(True)
        self.wall.clear()
        self.wall.setDragDropMode(
            QAbstractItemView.InternalMove if self.page == 3 else QAbstractItemView.DropOnly
        )
        self.wall.setMovement(self.wall.Movement.Free if self.page == 3 else self.wall.Movement.Static)
        self.wall.setDragEnabled(self.page == 3)
        ids = self.s["order"] if self.page == 3 else (self.photos if self.page == 0 else self.scores)
        near = {p["near"] for p in self.photos.values()}
        opener = preferred_opener(self.s, self.photos, self.s["purpose"]) if self.page == 1 else None
        for i, k in enumerate(ids):
            if k not in self.photos:
                continue
            photo = self.photos[k]
            e = self.edit(k)
            name = Path(photo["path"]).name
            dup = bool(photo["near"] or k in near)
            flag = e.get("flag", "")
            picked = k in self.s["order"]
            locked = k in self.s["locks"]
            if self.page != 3:
                if self.groups.currentIndex() > 0 and self.groups.currentText() != self.group(k):
                    continue
                if self.search.text().casefold() not in (name + e.get("tags", "")).casefold():
                    continue
                if not [
                    True,
                    picked,
                    not picked,
                    locked,
                    dup,
                    flag == "保留",
                    flag == "暂缓",
                    flag == "排除",
                    self.scores[k]["review"],
                    e.get("rights"),
                ][self.filters.currentIndex()]:
                    continue
            item = QListWidgetItem((f"{i + 1:02}   " if self.page == 3 else "") + name)
            item.setData(Qt.UserRole, k)
            tags = "  ".join(
                x
                for x in [
                    flag,
                    "首图偏好" if k == opener else "",
                    "锁定" if locked else "已选" if picked else "",
                    "相似" if dup else "",
                    "★" * e.get("stars", 0),
                ]
                if x
            )
            item.setData(
                Qt.UserRole + 1,
                dict(
                    file=self.preview_path(k) if self.page >= 2 else photo["thumb"],
                    tag=tags,
                    score=str(self.scores[k]["total"]),
                ),
            )
            item.setToolTip(name + "  ·  " + self.group(k))
            self.wall.addItem(item)
            if k in old:
                item.setSelected(True)
        self.resize_grid()
        if not self.wall.selectedItems() and self.wall.count():
            self.wall.setCurrentRow(0)
        self.wall.blockSignals(False)
        self.selection()

    def resize_grid(self, *_):
        self.wall.cols = 3 if self.page == 3 else self.cols.value()
        self.wall.aspect = 1.16 if self.page == 3 else 1
        self.wall.arrange()

    def selection(self):
        ids = self.selected()
        self.current = ids[0] if ids else ""
        self.status.setText(
            f"  {len(self.photos)} 张原片   /   选中 {len(ids)}   /   作品 {len(self.s['order'])} 张"
        )
        self.inspector()

    def reorder(self, source, dest):
        if self.page != 3:
            return
        order = self.s["order"][:]
        order.insert(dest, order.pop(source))
        if any(self.s["order"].index(k) != order.index(k) for k in self.s["locks"]):
            self.note("锁定位置不能被移动")
            self.populate()
        elif order != self.s["order"]:
            self.s["order"] = order
            self.s["why"] = {}
            self.save("拖动排序")

    def move_one(self, step):
        if not self.current:
            return
        order = self.s["order"]
        i = order.index(self.current)
        j = i + step
        if 0 <= j < len(order) and not {order[i], order[j]}.intersection(self.s["locks"]):
            order[i], order[j] = order[j], order[i]
            self.s["why"] = {}
            self.save("调整位置")
        else:
            self.note("已到边界或位置锁定")

    def modify(self, key, value):
        if not self.current or self.page >= 4:
            return
        for k in self.selected():
            self.s["edits"].setdefault(k, {})[key] = value
        self.save(
            {
                "flag": "挑片标记",
                "stars": "星级",
                "group": "场景分组",
                "tags": "标签",
                "alt": "照片说明",
                "rights": "展示授权",
            }.get(key, key)
        )

    def edit_text(self, key, title):
        value, ok = QInputDialog.getText(
            self, title, "修改选中照片，留空可清除", text=self.edit(self.current).get(key, "")
        )
        if ok:
            self.modify(key, value.strip())

    def lock(self):
        if not self.current or self.page >= 4:
            return
        for k in self.selected():
            if k not in self.s["order"]:
                self.s["order"].append(k)
            if k in self.s["locks"]:
                self.s["locks"].remove(k)
            else:
                self.s["locks"].append(k)
        self.save("切换锁位")

    def add_selected(self):
        if self.page == 3:
            self.go(1)
            self.filters.setCurrentText("候补")
            return
        for k in self.selected():
            if k not in self.s["order"]:
                self.s["order"].append(k)
        self.save("加入作品")

    def remove_selected(self):
        order = [k for k in self.s["order"] if k not in self.selected()]
        if any(k not in order or order.index(k) != self.s["order"].index(k) for k in self.s["locks"]):
            return self.inform("移除将影响已锁定位置，请先解锁")
        self.s["order"] = order
        self.s["why"] = {}
        self.save("移出作品")

    def pick(self, n):
        try:
            self.s["order"], self.s["why"] = choose(self.photos, self.s, n)
        except ValueError as error:
            return self.inform(str(error))
        self.save("按用途组图")
        self.go(3)
        if len(self.s["order"]) < n:
            self.note("候选不足，未重复使用照片")

    def inspect(self):
        if not self.current or self.page >= 4:
            return
        ids = self.selected()[:2]

        def work(progress, cancel):
            pairs = [(Path(self.photos[k]["path"]).name, read(self.photos[k]["path"])) for k in ids]
            if len(ids) == 1:
                pairs.append(("当前成片", develop(self.photos[ids[0]], ids[0], self.s, cancel=cancel)))
            return pairs

        self.run(
            "载入原图",
            work,
            lambda pairs: compare(self, pairs, "原片对比" if len(ids) == 2 else "原片与当前成片"),
        )

    def review_openers(self):
        ids = self.selected()
        if len(ids) != 2:
            return self.inform("请按住 Ctrl 选中两张候选，再打开首图对照。")

        def work(progress, cancel):
            pairs = []
            for i, key in enumerate(ids):
                check_cancel(cancel)
                photo = self.photos[key]
                name = Path(photo["path"]).name
                progress(i, len(ids), name)
                image = develop(photo, key, self.s, side=1200, cancel=cancel)
                pairs.append((key, name, image))
            check_cancel(cancel)
            return pairs

        def done(pairs):
            dialog = OpenerReview(self, pairs, self.s)
            try:
                if dialog.finish("保存对照"):
                    self.s["openers"], self.s["critique"] = dialog.values()
                    self.save("首图偏好与评语")
            finally:
                dialog.deleteLater()

        self.run("载入候选成片", work, done)

    def clear_layout(self, layout_box):
        while layout_box.count():
            w = layout_box.takeAt(0).widget()
            if w:
                w.hide()
                w.deleteLater()

    def inspector(self):
        self.clear_layout(self.r)
        add = self.r.addWidget
        add(label(self.s["purpose"] + "   /   " + self.s["theme"], "accent"))
        if self.page >= 4:
            if self.page == 9:
                self.workshop_side(add)
            elif self.page >= 6:
                self.creator_side(add)
            else:
                self.studio_side(add)
            self.r.addStretch()
            return
        if self.photos:
            if self.page in (0, 1, 3):
                lesson = active(self.s)
                add(
                    btn(
                        "练习 · " + lesson.title if lesson else "摄影研习室  →",
                        lambda: self.go(9),
                        "link",
                    )
                )
            if self.page in (0, 1):
                self.amount = num(self.pick_count, 1, 100)
                self.amount.valueChanged.connect(lambda n: setattr(self, "pick_count", n))
                add(
                    row(self.amount, btn("帮我选片", lambda: self.pick(self.amount.value()), "primary"))
                )
                add(row(btn("评分设置", self.weights), btn("AI 复核", self.analyze)))
                if self.page == 1:
                    add(btn("首图对照 · 选两张", self.review_openers))
            elif self.page == 2:
                self.develop_controls(add)
            else:
                self.portfolio_controls(add)
        else:
            add(label("第一步", "heading"))
            add(label("选一个拍摄目录。工作台按光线和拍摄时间分组，找出连拍和相似画面。", "muted"))
            add(label("第二步", "heading"))
            add(label("切换到智能选片，检查推荐和候补，再锁定喜欢的画面。", "muted"))
            add(label("第三步", "heading"))
            add(label("对比三种配方，调整顺序，导出作品或创建平台草稿。", "muted"))
            add(btn("跨项目加入作品", self.attach_project))
        if self.current:
            k = self.current
            sc = self.scores[k]
            add(label("", "rule"))
            add(
                row(
                    label(sc["total"], "number"),
                    None,
                    label(f"证据 {sc['coverage']}%" + (" · 待复核" if sc["review"] else ""), "chip"),
                )
            )
            add(
                label(
                    "   ·   ".join(
                        f"{d[:2]} {v if v is not None else '未评估'}" for d, v in zip(DIMS, sc["parts"])
                    ),
                    "muted",
                )
            )
            add(label("\n".join(sc["reasons"])))
            add(label(sc["risk"] + "，" + sc["tip"] + "。", "muted"))
            if self.page == 1:
                best = next((key for key in self.scores if eligible(self.s, key)), None)
                if best:
                    lines = ["单张最高分  " + Path(self.photos[best]["path"]).name]
                    purpose = self.s["purpose"]
                    manual = preferred_opener(self.s, self.photos, purpose)
                    if manual:
                        lines.append("首图偏好  " + Path(self.photos[manual]["path"]).name)
                    if purpose != "小红书封面":
                        red = preferred_opener(self.s, self.photos, "小红书封面")
                        cover = red or next(key for key in self.covers if eligible(self.s, key))
                        lines.append(
                            ("小红书手选  " if red else "小红书推荐  ")
                            + Path(self.photos[cover]["path"]).name
                        )
                    add(label("\n".join(lines), "chip"))
            notes = self.s.get("critique", {}).get(k, {})
            for field, caption in [("keep", "保留"), ("watch", "复查")]:
                if notes.get(field):
                    add(label(f"{caption} · {notes[field]}"))
            if self.page in (0, 1, 3):
                add(self.shot_control(k))
            add(label(self.group(k), "accent"))
            add(row(btn("锁定 / 解锁", self.lock), btn("暂缓", lambda: self.modify("flag", "暂缓"))))
            stars = combo(["未标星"] + ["★" * i for i in range(1, 6)])
            stars.setCurrentIndex(self.edit(k).get("stars", 0))
            stars.activated.connect(lambda i: self.modify("stars", i))
            add(
                row(
                    stars,
                    btn("标签", lambda: self.edit_text("tags", "标签")),
                    btn("分组", lambda: self.edit_text("group", "设置或合并场景")),
                )
            )
            add(
                label(
                    "  ".join(f"{a} {b}" for a, b in self.photos[k]["meta"].items())
                    or "无可用拍摄参数",
                    "muted",
                )
            )
            add(label(self.edit(k).get("tags", ""), "muted"))
        self.r.addStretch()

    def weights(self):
        d = Form(self, "评分与个人偏好", 470, 490)
        purpose = d.field("用途", combo(WEIGHTS, self.s["purpose"]))
        boxes = [d.field(name, num(w)) for name, w in zip(DIMS, self.s["weights"][self.s["purpose"]])]
        purpose.currentTextChanged.connect(
            lambda t: [b.setValue(w) for b, w in zip(boxes, self.s["weights"][t])]
        )
        personal = d.field("个人偏好 %", num(self.s["personal"], 0, 80))
        d.note(
            "缺失项不会计为零。有效权重覆盖不足 65% 时待复核。标星 4 以上或已发布样片达到 3 张才加入偏好。"
        )

        def reset_preferences():
            if not ask(
                d,
                "清除本项目偏好？",
                "清除星级、手选首图、偏好权重和已发布样片偏好。保留评语和发布回执，可从历史恢复。",
            ):
                return
            for edit in self.s["edits"].values():
                edit.pop("stars", None)
            self.s.update(personal=0, published=[], openers={})
            self.save("清除偏好")
            d.reject()

        d.form.addRow(btn("清除本项目偏好", reset_preferences))
        if d.finish():
            if not sum(b.value() for b in boxes):
                return self.inform("请至少为一项分配权重")
            self.s["purpose"] = purpose.currentText()
            self.s["weights"][purpose.currentText()] = [b.value() for b in boxes]
            self.s["personal"] = personal.value()
            self.save("更新评分")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("VemoPreset")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    home = os.environ.get("VEMO_HOME")
    if "--home" in sys.argv:
        index = sys.argv.index("--home")
        if index + 1 >= len(sys.argv) or sys.argv[index + 1].startswith("--"):
            return 2
        home = sys.argv[index + 1]
    if "--blind" in sys.argv:
        index = sys.argv.index("--blind")
        if index + 1 >= len(sys.argv):
            return 2
        return open_ballot(None, Path(sys.argv[index + 1]), Library(home) if home else None)
    local = (
        QSettings(str(Path(home) / "studio.ini"), QSettings.IniFormat)
        if home and ("--lab" in sys.argv or "--home" in sys.argv)
        else None
    )
    window = Main(home, local)

    def message(kind, exc, tb):
        if issubclass(kind, KeyboardInterrupt):
            app.quit()
        else:
            window.inform(str(exc) or kind.__name__, "操作未完成")

    sys.excepthook = message
    window.show()
    if "--lab" in sys.argv:
        QTimer.singleShot(100, window.taste_lab)
    if "--example" in sys.argv:
        QTimer.singleShot(100, window.demo)
    return app.exec()
