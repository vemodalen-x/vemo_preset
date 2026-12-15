"""Compare developed photos without changing the crop, scores or draft order."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QLineEdit

from .ranking import WEIGHTS, eligible
from .widgets import Form, combo, label, panel, pix, row

FRAMES = {"原画幅": None, "手机 3:4": (156, 208), "手机 4:5": (160, 200)}


class OpenerReview(Form):
    def __init__(self, parent, pairs, state):
        super().__init__(parent, "首图对照", 840, 610)
        self.openers = state.get("openers", {}).copy()
        self.critique = state.get("critique", {}).copy()
        self.notes = {}
        self.previews = []
        self.frame = combo(FRAMES)
        self.form.addRow(
            row(label("对比当前成片，手机预览仅模拟居中裁切。", "muted", False), None, self.frame)
        )
        self.preference = combo([])
        self.preference.addItem("按用途自动选择", None)
        cards = []
        for letter, (key, name, image) in zip("AB", pairs, strict=True):
            card, layout = panel("tile", 12)
            cards.append(card)
            title = label("", "accent", False)
            title.setText(
                f"{letter}   /   " + title.fontMetrics().elidedText(name, Qt.ElideMiddle, 300)
            )
            title.setToolTip(name)
            layout.addWidget(title)
            picture = label("")
            picture.setAlignment(Qt.AlignCenter)
            picture.setFixedHeight(234)
            layout.addWidget(picture)
            self.previews.append((picture, pix(image)))
            fields = self.notes[key] = {}
            for field, caption, hint in [
                ("keep", "保留", "第一眼看见什么？"),
                ("watch", "复查", "哪些细节分散了注意力？"),
            ]:
                edit = fields[field] = QLineEdit()
                edit.setMaxLength(120)
                edit.setPlaceholderText(hint)
                edit.setText(self.critique.get(key, {}).get(field, ""))
                layout.addWidget(row(label(caption, "muted", False), edit))

            allowed = eligible(state, key)
            status = "" if allowed else " · 已" + state["edits"][key]["flag"]
            self.preference.addItem(f"选 {letter} 作为首图" + status, key)
            self.preference.model().item(self.preference.count() - 1).setEnabled(allowed)

        self.form.addRow(row(*cards))
        self.frame.currentTextChanged.connect(self.draw)
        self.draw()
        self.purpose = combo(WEIGHTS, state["purpose"])
        self.form.addRow(row(label("设置用途", wrap=False), self.purpose, self.preference, None))
        self.purpose.currentTextChanged.connect(self.show_preference)
        self.preference.currentIndexChanged.connect(self.record_preference)
        self.show_preference()
        self.note(
            "各用途可分别指定首图。下次按相应用途选片时生效，锁位、排除、暂缓和研习室练习优先。\n"
            "评语仅存于本地项目。保存不改变现有作品顺序和草稿。"
        )

    def draw(self):
        size = FRAMES[self.frame.currentText()]
        for widget, photo in self.previews:
            if size is None:
                preview = photo.scaled(342, 234, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            else:
                w, h = size
                preview = photo.scaled(w, h, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                preview = preview.copy((preview.width() - w) // 2, (preview.height() - h) // 2, w, h)
            widget.setPixmap(preview)

    def show_preference(self):
        choice = self.preference
        key = self.openers.get(self.purpose.currentText())
        with QSignalBlocker(choice):
            if choice.count() > 3:
                choice.removeItem(3)
            if key and key not in self.notes:
                choice.addItem("保留已选的另一张首图", key)
            choice.setCurrentIndex(choice.findData(key) if key else 0)

    def record_preference(self):
        purpose = self.purpose.currentText()
        key = self.preference.currentData()
        if key:
            self.openers[purpose] = key
        else:
            self.openers.pop(purpose, None)

    def values(self):
        notes = self.critique.copy()
        for key, fields in self.notes.items():
            entry = {name: edit.text().strip() for name, edit in fields.items() if edit.text().strip()}
            if entry:
                notes[key] = entry
            else:
                notes.pop(key, None)
        return self.openers.copy(), notes
