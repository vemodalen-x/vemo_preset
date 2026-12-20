from pathlib import Path

from PIL.ImageQt import ImageQt
from PySide6.QtCore import QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

STYLE = """
* {color:#ebeae6; font-family:"Microsoft YaHei UI","Noto Sans CJK SC",sans-serif; font-size:13px;}
QMainWindow,QDialog,QMessageBox,QWidget#base {background:#141619}
QToolTip {color:#202328; background:#f7e4bb; border:0;padding:5px}
QFrame#side,QFrame#panel,QWidget#side {background:#1b1e22}
QFrame#bar {background:#1b1e22;border-bottom:1px solid #2c3035}
QLabel {background:transparent;}
QLabel#logo {font: bold 22px "Segoe UI";color:#ffd69a;letter-spacing:2px;}
QLabel#muted {color:#a0a7af;font-size:12px}
QFrame#tile {background:#20242a; border:1px solid #30353b; border-radius:12px}
QFrame#hero {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #34302d,stop:1 #1c292c);border:1px solid #413e37;border-radius:14px}
QTableWidget{alternate-background-color:#1d2125}
QLabel#heading {font-size:18px;font-weight:700}
QLabel#big {font-size:29px;font-weight:700;}
QLabel#accent {color:#ffd194;font-weight:600}
QLabel#chip {color:#c6dbcf;padding:7px;background:#23332f;border-radius:6px;}
QLabel#number {color:#ffd194;font-size:32px;font-weight:700}
QLabel#rule {background:#303337;max-height:1px;min-height:1px}
QPushButton {background:#2a2e34;border:1px solid #383d44;border-radius:7px;padding:7px 11px;}
QPushButton:hover {background:#383f48;border-color:#505963}
QPushButton:pressed {background:#191b1f}
QPushButton:disabled {color:#717780;border-color:#303338;background:#23272b}
QPushButton#primary {color:#241e18; background:#ffd095;border:0;font-weight:bold;padding:9px 14px}
QPushButton#primary:hover {background:#ffe3be}
QPushButton#primary:disabled {color:#9ba1aa;background:#2d3238}
QPushButton#nav {text-align:left;font-size:14px;padding:7px 10px;border:none;background:transparent;color:#b5bdc5}
QPushButton#nav:hover {background:#272b32}
QPushButton#nav:checked {background:#3a322b;color:#ffd095;font-weight:bold}
QPushButton#link {background:transparent;border:none;color:#ffce94;text-align:left;padding-left:2px}
QCheckBox {spacing:7px}
QLineEdit,QPlainTextEdit,QComboBox,QSpinBox,QDateTimeEdit,QListWidget,QTextBrowser,QTableWidget {
  padding:6px;background:#121417;selection-background-color:#765533;border:1px solid #363b43;border-radius:6px;}
QComboBox QAbstractItemView,QMenu {background:#252930;selection-background-color:#544232;}
QListWidget#wall,QScrollArea,QGraphicsView {border:0;padding:0;background:transparent}
QListWidget::item:selected {background:#554332}
QScrollBar:vertical {width:9px;background:transparent}
QScrollBar::handle:vertical {background:#474e57;min-height:28px;border-radius:4px}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0}
QProgressBar {background:#111418;border:0;text-align:center}
QProgressBar::chunk {background:#90643d}
QSlider::groove:horizontal {height:4px;background:#394047;border-radius:2px}
QSlider::sub-page:horizontal {background:#efbc84}
QSlider::handle:horizontal {background:#ffd195;width:12px;margin:-4px 0;border-radius:6px}
QHeaderView::section{background:#2b3036;color:#bebebe;padding:6px;border:0}
QTabBar::tab{padding:9px;background:#262a30} QTabBar::tab:selected{color:#ffd095;background:#39332e}
"""


def label(text, role="", wrap=True):
    w = QLabel(str(text))
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(role)
    w.setWordWrap(wrap)
    return w


def btn(text, func, role=""):
    w = QPushButton(text)
    w.setObjectName(role)
    w.setAutoDefault(False)
    w.clicked.connect(lambda checked=False: func())
    return w


def combo(items, value=None):
    w = QComboBox()
    w.addItems(list(items))
    if value is not None:
        w.setCurrentText(str(value))
    return w


def num(value=0, lo=0, hi=100):
    w = QSpinBox()
    w.setRange(lo, hi)
    w.setValue(int(value))
    return w


def row(*widgets):
    w = QWidget()
    layout_box = QHBoxLayout(w)
    layout_box.setContentsMargins(0, 0, 0, 0)
    layout_box.setSpacing(6)
    for a in widgets:
        if a is None:
            layout_box.addStretch()
        else:
            layout_box.addWidget(a)
    return w


def panel(name="side", margin=16):
    w = QFrame()
    w.setObjectName(name)
    layout_box = QVBoxLayout(w)
    layout_box.setContentsMargins(margin, margin, margin, margin)
    layout_box.setSpacing(10)
    return w, layout_box


def scroll(widget):
    w = QScrollArea()
    w.setWidgetResizable(True)
    w.setWidget(widget)
    w.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    return w


def pix(im):
    return QPixmap.fromImage(ImageQt(im.convert("RGBA")))


def show_image(w, im, width, height):
    w.setPixmap(pix(im).scaled(width, height, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    w.setAlignment(Qt.AlignCenter)


def ask(parent, title, description):
    m = QMessageBox(parent)
    m.setWindowTitle(title)
    m.setTextFormat(Qt.PlainText)
    m.setText(description)
    yes = m.addButton("确认", QMessageBox.AcceptRole)
    cancel = m.addButton("取消", QMessageBox.RejectRole)
    m.setDefaultButton(cancel)
    m.exec()
    return m.clickedButton() == yes


def openfile(path):
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).resolve())))


class Form(QDialog):
    def __init__(self, parent, title, width=500, height=550):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(width, height)
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(18, 16, 18, 16)
        self.outer.addWidget(label(title, "heading"))
        self.body, self.l = panel("base", 4)
        self.outer.addWidget(scroll(self.body), 1)
        self.form = QFormLayout()
        self.form.setHorizontalSpacing(16)
        self.form.setVerticalSpacing(10)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.l.addLayout(self.form)
        self.fields = {}
        self._check = None

    def field(self, k, v="", multiline=False):
        if isinstance(v, QWidget):
            w = v
        elif multiline:
            w = QPlainTextEdit(v)
            w.setFixedHeight(72)
        else:
            w = QLineEdit(str(v))
        self.form.addRow(k, w)
        self.fields[k] = w
        return w

    def values(self):
        def value(w):
            if isinstance(w, QComboBox):
                return w.currentText()
            if isinstance(w, QSpinBox):
                return w.value()
            if isinstance(w, QCheckBox):
                return w.isChecked()
            if isinstance(w, QPlainTextEdit):
                return w.toPlainText().strip()
            return w.text().strip()

        return {k: value(w) for k, w in self.fields.items()}

    def note(self, text, role="muted"):
        w = label(text, role)
        self.form.addRow(w)
        return w

    def finish(self, text="保存", *, cancel=True):
        self.l.addStretch()
        actions = [btn("取消", self.reject)] if cancel else []
        self.outer.addWidget(row(None, *actions, btn(text, self.accept, "primary")))
        return self.exec()

    def accept(self):
        if self._check is None or self._check():
            super().accept()

    def collect(self, text, build):
        """Validate before closing. A cancelled review leaves every input intact."""
        error = label("", "accent")
        error.hide()
        self.outer.addWidget(error)
        result = None

        def check():
            nonlocal result
            error.hide()
            try:
                result = build()
            except ValueError as exc:
                error.setText(str(exc))
                error.show()
                return False
            return result is not None

        self._check = check
        try:
            if self.finish(text) and (result is not None or check()):
                return result
        finally:
            self._check = None


class Worker(QThread):
    changed = Signal(int, int, str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.value = None
        self.error = None

    def run(self):
        try:
            self.value = self.fn(self.changed.emit, self.isInterruptionRequested)
        except Exception as e:
            self.error = e


class Thumb(QStyledItemDelegate):
    def __init__(self, parent):
        super().__init__(parent)
        self.cache = {}

    def sizeHint(self, option, index):
        return self.parent().gridSize()

    def paint(self, p, opt, index):
        data = index.data(Qt.UserRole + 1)
        if not data:
            return
        selected = self.parent().selectionModel().isSelected(index)
        r = opt.rect.adjusted(5, 5, -5, -5)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#ffcd92"), 2) if selected else Qt.NoPen)
        p.setBrush(QColor("#3a322b" if selected else "#202329"))
        p.drawRoundedRect(r, 8, 8)
        frame = r.adjusted(5, 5, -5, -34)
        key = (data["file"], frame.width(), frame.height())
        if key not in self.cache:
            if len(self.cache) >= 150:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = QPixmap(key[0]).scaled(
                frame.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
            )
        im = self.cache[key]
        p.drawPixmap(
            frame.x() + (frame.width() - im.width()) // 2,
            frame.y() + (frame.height() - im.height()) // 2,
            im,
        )

        def badge(x, y, text, c):
            size = p.fontMetrics().horizontalAdvance(text) + 13
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(15, 18, 21, 216))
            p.drawRoundedRect(x, y, size, 22, 5, 5)
            p.setPen(QColor(c))
            p.drawText(x + 6, y + 16, text)

        badge(r.x() + 9, r.y() + 9, data["score"], "#ffd090")
        if data["tag"]:
            badge(r.x() + 9, frame.bottom() - 24, data["tag"], "#daeedf")
        p.setPen(QColor("#efece8"))
        p.drawText(
            r.adjusted(10, r.height() - 31, -8, -3),
            Qt.AlignVCenter,
            p.fontMetrics().elidedText(index.data(), Qt.ElideMiddle, r.width() - 18),
        )
        p.restore()


class Wall(QListWidget):
    dropped = Signal(str)
    moved = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setObjectName("wall")
        self.setViewMode(QListWidget.IconMode)
        self.setMovement(QListWidget.Static)
        self.setResizeMode(QListWidget.Adjust)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
        self.setAcceptDrops(True)
        self.setItemDelegate(Thumb(self))
        self.setUniformItemSizes(True)
        self.cols = 4
        self.aspect = 1
        self.setGridSize(QSize(190, 220))

    def arrange(self):
        side = max(110, (self.viewport().width() - 12) // self.cols)
        size = QSize(side, int(side * self.aspect) + 28)
        if size != self.gridSize():
            self.setGridSize(size)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.arrange()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            self.dropped.emit(e.mimeData().urls()[0].toLocalFile())
            e.acceptProposedAction()
        elif e.source() is self:
            dest = self.indexAt(e.position().toPoint()).row()
            source = self.currentRow()
            e.ignore()  # Move the project entry ourselves, not Qt's free-position icon.
            if source >= 0 and dest >= 0 and source != dest:
                QTimer.singleShot(0, lambda: self.moved.emit(source, dest))
        else:
            super().dropEvent(e)


class Canvas(QGraphicsView):
    zoomed = Signal(float)

    def __init__(self, im, paint=False):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.item = self.scene().addPixmap(pix(im))
        self.paint_mode = paint
        self.strokes = []
        self.radius = 0.035
        self.setDragMode(QGraphicsView.NoDrag if paint else QGraphicsView.ScrollHandDrag)
        self.setMinimumSize(140, 160)
        QTimer.singleShot(0, self.fit)

    def fit(self):
        self.fitInView(self.item, Qt.KeepAspectRatio)

    def wheelEvent(self, e):
        self.zoomed.emit(1.2 if e.angleDelta().y() > 0 else 1 / 1.2)

    def brush(self, e):
        point = self.mapToScene(e.position().toPoint())
        box = self.item.boundingRect()
        if not box.contains(point):
            return
        x, y = point.x(), point.y()
        include = bool(e.buttons() & Qt.LeftButton)
        self.strokes.append([x / box.width(), y / box.height(), self.radius, include])
        r = self.radius * min(box.width(), box.height())
        self.scene().addEllipse(
            x - r,
            y - r,
            r * 2,
            r * 2,
            QPen(Qt.NoPen),
            QBrush(QColor(255, 180, 80, 100) if include else QColor(50, 140, 255, 120)),
        )

    def mousePressEvent(self, e):
        if self.paint_mode:
            self.brush(e)
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.paint_mode and e.buttons():
            self.brush(e)
        else:
            super().mouseMoveEvent(e)


def compare(parent, pairs, title):
    d = QDialog(parent)
    d.setWindowTitle(title)
    d.resize(1150, 730)
    layout = QVBoxLayout(d)
    layout.addWidget(label(title, "heading"))
    line = QHBoxLayout()
    layout.addLayout(line, 1)
    views = []

    def zoom(n):
        for v in views:
            v.scale(n, n)

    for caption, im in pairs:
        box, layout_box = panel("side", 6)
        layout_box.addWidget(label(caption, "accent"))
        v = Canvas(im)
        v.zoomed.connect(zoom)
        layout_box.addWidget(v)
        views.append(v)
        line.addWidget(box)

    def sync(source, axis, x):
        bar = getattr(source, axis)()
        for v in views:
            target = getattr(v, axis)()
            target.blockSignals(True)
            target.setValue(round(x * target.maximum() / max(1, bar.maximum())))
            target.blockSignals(False)

    for v in views:
        for axis in ("horizontalScrollBar", "verticalScrollBar"):
            getattr(v, axis)().valueChanged.connect(lambda x, src=v, a=axis: sync(src, a, x))
    layout.addWidget(
        row(
            label("滚轮同步缩放 · 拖动检查细节", "muted"),
            None,
            btn("100%", lambda: [v.resetTransform() for v in views]),
            btn("适应", lambda: [v.fit() for v in views]),
            btn("关闭", d.accept),
        )
    )
    d.exec()
    d.deleteLater()


def filmstrip():
    """An original vector illustration for the empty library."""
    from PySide6.QtGui import QLinearGradient

    pixmap = QPixmap(808, 314)
    pixmap.fill(Qt.transparent)
    p = QPainter(pixmap)
    p.scale(2, 2)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    for i, colors in enumerate(
        [
            ("#42545b", "#d79c76", "#293134"),
            ("#c5e3d8", "#f0d6ab", "#537472"),
            ("#985c53", "#f7c892", "#303346"),
        ]
    ):
        p.save()
        p.translate(65 + 121 * i, 75)
        p.rotate([-6, 1, 7][i])
        p.setBrush(QColor("#303336"))
        p.drawRoundedRect(-58, -66, 116, 132, 6, 6)
        g = QLinearGradient(0, -58, 0, 38)
        g.setColorAt(0, QColor(colors[0]))
        g.setColorAt(1, QColor(colors[1]))
        p.setBrush(g)
        p.drawRect(-52, -60, 104, 108)
        p.setBrush(QColor("#ffe2aa" if i != 1 else "#fff6e4"))
        p.drawEllipse([6, -36, -28][i], [-34, -35, -14][i], 36, 36)
        p.setBrush(QColor(colors[2]))
        if i == 1:
            from PySide6.QtCore import QPoint
            from PySide6.QtGui import QPolygon

            p.drawPolygon(
                QPolygon(
                    [QPoint(-52, 24), QPoint(21, -11), QPoint(52, 5), QPoint(52, 48), QPoint(-52, 48)]
                )
            )
            p.setBrush(QColor("#35545a"))
            p.drawPolygon(QPolygon([QPoint(-52, 12), QPoint(52, 41), QPoint(52, 48), QPoint(-52, 48)]))
        else:
            for j in range(8):
                x = -52 + j * 13
                y = ((j * 17 + 9 * i) % 39) - 10
                p.setBrush(QColor(colors[2]))
                p.drawRect(x, y, 13, 48 - y)
                p.setBrush(QColor("#f3be83"))
                p.drawRect(x + 4, y + 5, 4, 3)
        p.setBrush(QColor("#71767a"))
        for x in range(-50, 51, 11):
            p.drawRoundedRect(x, 54, 5, 4, 1, 1)
        p.restore()
    p.end()
    icon = label("")
    pixmap.setDevicePixelRatio(2)
    icon.setPixmap(pixmap)
    return icon
