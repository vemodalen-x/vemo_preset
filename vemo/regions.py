"""A per-photo override for small, occluded or off-axis faces."""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPen
from PySide6.QtWidgets import QDialog, QGraphicsView, QVBoxLayout

from .widgets import Canvas, btn, label, row


def face_box(start, end, bounds):
    rect = QRectF(start, end).normalized().intersected(bounds)
    if rect.width() < 5 or rect.height() < 5:
        return None
    return [
        (rect.center().x() - bounds.left()) / bounds.width(),
        (rect.center().y() - bounds.top()) / bounds.height(),
        rect.width() / bounds.width(),
        rect.height() / bounds.height(),
    ]


class FaceCanvas(Canvas):
    changed = Signal(str)

    def __init__(self, image, automatic):
        super().__init__(image)
        self.setDragMode(QGraphicsView.NoDrag)
        self.zoomed.connect(lambda n: self.scale(n, n))
        self.automatic = automatic
        self.start = None
        self.rings = []
        self.override = None

    def select(self, regions):
        self.override = regions
        for ring in self.rings:
            self.scene().removeItem(ring)
        self.rings.clear()
        visible = self.automatic if regions is None else regions
        pen = QPen(QColor("#ffd095"), 2)
        pen.setCosmetic(True)
        bounds = self.item.boundingRect()
        w, h = bounds.width(), bounds.height()
        for x, y, fw, fh in visible:
            self.rings.append(
                self.scene().addEllipse((x - fw / 2) * w, (y - fh / 2) * h, fw * w, fh * h, pen)
            )
        text = (
            f"自动检测到 {len(visible)} 处"
            if regions is None
            else ("手动指定主脸" if regions else "已跳过人脸局部调整")
        )
        self.changed.emit(text)

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        point = self.mapToScene(event.position().toPoint())
        if self.item.boundingRect().contains(point):
            self.start = point
        event.accept()

    def drag(self, event):
        end = self.mapToScene(event.position().toPoint())
        box = face_box(self.start, end, self.item.boundingRect())
        if box:
            self.select([box])
        event.accept()

    def mouseMoveEvent(self, event):
        if self.start is None:
            return super().mouseMoveEvent(event)
        self.drag(event)

    def mouseReleaseEvent(self, event):
        if self.start is None or event.button() != Qt.LeftButton:
            return super().mouseReleaseEvent(event)
        self.drag(event)
        self.start = None


class FaceDialog(QDialog):
    def __init__(self, parent, image, automatic, override):
        super().__init__(parent)
        self.setWindowTitle("指定人脸 · 当前照片")
        self.resize(900, 680)
        layout = QVBoxLayout(self)
        layout.addWidget(label("从额头一侧拖到下巴另一侧，框住主要人物的脸。滚轮可放大。"))
        layout.addWidget(
            label("这一设置只影响当前照片的个人、画报和封面配方。开启保护肤色后生效。", "muted")
        )
        self.view = FaceCanvas(image, automatic)
        layout.addWidget(self.view, 1)
        status = label("", "accent")
        self.view.changed.connect(status.setText)
        self.view.select(override)
        layout.addWidget(
            row(
                status,
                None,
                btn("适应窗口", self.view.fit),
                btn("恢复自动", lambda: self.view.select(None)),
                btn("跳过人脸", lambda: self.view.select([])),
            )
        )
        layout.addWidget(
            row(None, btn("取消", self.reject), btn("保存到当前照片", self.accept, "primary"))
        )
