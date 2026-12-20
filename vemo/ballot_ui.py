"""Source-neutral, resumable local comparisons."""

from collections import Counter

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QSizePolicy,
    QVBoxLayout,
)

from .blind import LETTERS, PASS, REASONS, photo
from .images import read
from .widgets import btn, combo, compare, label, openfile, panel, pix, row


class BlindReview(QDialog):
    def __init__(self, parent, ballot, on_reveal=None):
        super().__init__(parent)
        self.ballot = ballot
        self.on_reveal = on_reveal
        self.setWindowTitle("Vemo Studio 3.0.2   /   盲选放映室")
        self.resize(
            min(1470, QApplication.primaryScreen().availableGeometry().width() - 32),
            min(930, QApplication.primaryScreen().availableGeometry().height() - 64),
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(14)
        self.title = label("", "heading", False)
        self.counter = label("", "accent", False)
        self.zoom = btn("同步放大", self.inspect)
        layout.addWidget(row(self.title, None, self.counter, self.zoom))
        self.cards = []
        self.pictures = []
        self.buttons = []
        self.images = []
        self.solo = None
        line = QHBoxLayout()
        line.setSpacing(12)
        layout.addLayout(line, 1)
        for i, letter in enumerate(LETTERS):
            card, cl = panel("tile", 10)
            self.cards.append(card)
            line.addWidget(card, 1)
            img = label("")
            img.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
            img.setAlignment(Qt.AlignCenter)
            self.pictures.append(img)
            cl.addWidget(img, 1)
            pick = btn("选 " + letter, lambda k=letter: self.vote(k))
            self.buttons.append(pick)
            cl.addWidget(
                row(
                    label(letter, "heading"), None, btn("单看 / 并排", lambda k=i: self.toggle(k)), pick
                )
            )
            QShortcut(QKeySequence(letter), self, activated=lambda k=letter: self.vote(k))
            QShortcut(QKeySequence(str(i + 1)), self, activated=lambda k=i: self.toggle(k))
        self.reason = combo(["可选理由", *REASONS])
        self.status = label("", "muted")
        self.results = btn("揭晓并导出", self.reveal, "primary")
        layout.addWidget(
            row(
                btn("上一张", lambda: self.move(-1)),
                btn("下一张", lambda: self.move(1)),
                None,
                self.reason,
                btn(PASS, lambda: self.vote(PASS)),
                self.results,
            )
        )
        layout.addWidget(self.status)
        QShortcut(QKeySequence("Left"), self, activated=lambda: self.move(-1))
        QShortcut(QKeySequence("Right"), self, activated=lambda: self.move(1))
        self.load_frame(self.ballot.next_open())

    def load_frame(self, i):
        files = [photo(self.ballot.folder, i, k) for k in LETTERS]
        images = [pix(read(p, 1400)) for p in files]
        self.index = i
        self.images = images
        self.solo = None
        for card in self.cards:
            card.show()
        self.layout().activate()
        self.fit()
        self.update_status()

    def update_status(self):
        b = self.ballot
        prior = b.results.get(str(self.index), {})
        self.title.setText(
            f"{b.frames[self.index]['series']}    /    {self.index + 1:02}  —  {len(b.frames):02}"
        )
        self.counter.setText(f"已选 {len(b.results)} / {len(b.frames)}")
        self.results.setEnabled(b.complete)
        self.results.setText(
            "揭晓并导出" if b.complete else f"还差 {len(b.frames) - len(b.results)} 张"
        )
        self.reason.setCurrentIndex(self.reason.findText(prior["reason"]) if prior.get("reason") else 0)
        for letter, button in zip(LETTERS, self.buttons):
            picked = prior.get("choice") == letter
            button.setText(("已选 " if picked else "选择 ") + letter)
            button.setObjectName("primary" if picked else "")
            button.style().unpolish(button)
            button.style().polish(button)
        info = "本张已选「" + prior["choice"] + "」" if prior else "本张待选"
        self.status.setText(
            info + "   ·   A / B / C 投票，1 / 2 / 3 单看，再按返回。选择后自动保存，可回看改选。"
        )

    def toggle(self, i):
        self.solo = None if self.solo == i else i
        for k, w in enumerate(self.cards):
            w.setVisible(self.solo is None or self.solo == k)
        self.layout().activate()
        self.fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def fit(self):
        for widget, image in zip(self.pictures, self.images):
            if widget.width() > 1 and widget.height() > 1:
                widget.setPixmap(
                    image.scaled(widget.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                )

    def move(self, step):
        try:
            self.load_frame((self.index + step) % len(self.ballot.frames))
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "照片无法打开", str(e))

    def vote(self, letter):
        if self.solo is not None and letter not in (LETTERS[self.solo], PASS):
            return
        try:
            self.ballot.choose(
                self.index, letter, self.reason.currentText() if self.reason.currentIndex() else ""
            )
        except OSError as e:
            QMessageBox.warning(self, "选择未保存", str(e))
            return
        self.update_status()
        if not self.ballot.complete:
            self.move(self.ballot.next_open() - self.index)

    def inspect(self):
        try:
            compare(
                self,
                [(k, read(photo(self.ballot.folder, self.index, k))) for k in LETTERS],
                "同一画面   /   对比眼神、肤质、亮部与边缘",
            )
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "照片无法打开", str(e))

    def reveal(self):
        reports = self.ballot.report()
        counts = Counter(r["style"] for r in reports)
        heading = "    ".join(f"{name}  {n}" for name, n in counts.items())
        lines = [
            f"{i + 1:02}    {r['series']}    {r['choice']}   ·   {r['style']}   {r['reason']}"
            for i, r in enumerate(reports)
        ]
        if self.on_reveal:
            try:
                self.on_reveal(self.ballot.key, reports)
            except (ValueError, OSError) as e:
                QMessageBox.warning(self, "投票已保存，偏好未更新", str(e))
                return
        dialog = QMessageBox(self)
        dialog.setTextFormat(Qt.PlainText)
        dialog.setWindowTitle("盲选结果")
        dialog.setText(heading)
        dialog.setDetailedText("\n".join(lines))
        notice = ""
        if self.ballot.benchmark:
            notice = "已更新关联的光色对照。" if self.on_reveal else "独立对照包不参与偏好学习。"
        dialog.setInformativeText(
            notice + "展开详细信息查看逐张选择。导出会复制选中的成片和结果表，跳过「都不选」。"
        )
        export = dialog.addButton("导出所选", QMessageBox.AcceptRole)
        dialog.addButton("返回", QMessageBox.RejectRole)
        dialog.exec()
        if dialog.clickedButton() == export:
            folder = QFileDialog.getExistingDirectory(self, "选择导出位置")
            if folder:
                try:
                    openfile(self.ballot.export(folder))
                except OSError as e:
                    QMessageBox.warning(self, "导出失败", str(e))
