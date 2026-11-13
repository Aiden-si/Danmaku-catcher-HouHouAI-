# -*- coding: utf-8 -*-
"""自绘小组件：状态灯、二维码、小票预览、弹幕日志行。

这些组件只关心"画什么"和"怎么响应鼠标"，不关心业务数据从哪来。
新增 UI 小组件时，优先放到这里，保持 main_window 精简。
"""
import random

from PyQt6.QtCore import Qt, QRect, QRectF, QSize, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget,
)

try:  # 小票预览里画真二维码，没装就画示意图。
    import qrcode
except ImportError:
    qrcode = None

from . import label as label_mod
from .config import LABEL_DPI, LABEL_WIDTH_MM, LABEL_HEIGHT_MM


class StatusDot(QWidget):
    """状态指示灯：灰=未连 / 绿=运行中 / 红=断开重连。"""

    def __init__(self):
        super().__init__()
        self.setFixedSize(18, 18)
        self._color = QColor("#8b93a1")

    def set_color(self, color: str):
        self._color = QColor(color)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        halo = QColor(self._color)
        halo.setAlpha(55)
        p.setBrush(halo)
        p.drawEllipse(1, 1, 16, 16)
        p.setBrush(self._color)
        p.drawEllipse(5, 5, 8, 8)


class QRWidget(QWidget):
    """二维码：装了 qrcode 库画真码，否则画示意图。"""

    def __init__(self, size=92):
        super().__init__()
        self.setFixedSize(size, size)
        self._matrix = []
        self.set_text("DEMO")

    def set_text(self, text: str):
        if qrcode:
            qr = qrcode.QRCode(border=0, box_size=1,
                               error_correction=qrcode.constants.ERROR_CORRECT_M)
            qr.add_data(text)
            qr.make(fit=True)
            self._matrix = qr.get_matrix()
        else:
            n = 21
            rnd = random.Random(text)
            m = [[rnd.random() > 0.5 for _ in range(n)] for _ in range(n)]

            def finder(r, c):
                for i in range(7):
                    for j in range(7):
                        edge = i in (0, 6) or j in (0, 6)
                        core = 2 <= i <= 4 and 2 <= j <= 4
                        m[r + i][c + j] = edge or core

            finder(0, 0)
            finder(0, n - 7)
            finder(n - 7, 0)
            self._matrix = m
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("white"))
        n = len(self._matrix)
        if not n:
            return
        cell = self.width() / n
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#111111"))
        for r, row in enumerate(self._matrix):
            for c, v in enumerate(row):
                if v:
                    p.drawRect(QRectF(c * cell, r * cell, cell + 0.6, cell + 0.6))


class ReceiptPreview(QFrame):
    """可点击并拖拽字段的所见即所得标签预览。"""

    fieldSelected = pyqtSignal(str)
    layoutDragged = pyqtSignal(str, float, float)

    def __init__(self):
        super().__init__()
        self.setObjectName("paper")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setFixedWidth(270)
        self._job = None
        self._boxes = {}
        self._image_size = QSize()
        self._drag_key = None
        self._drag_offset = (0, 0)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        self.canvas = QLabel()
        self.canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.canvas.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.canvas)

    def set_job(self, job: dict):
        self._job = job
        image, self._boxes = label_mod.make_label_image(job, return_boxes=True)
        self._image_size = QSize(*image.size)
        ratio = image.height / image.width
        self.setFixedHeight(max(160, min(390, round(254 * ratio + 16))))
        qimage = ImageQt(image)
        pixmap = QPixmap.fromImage(qimage)
        self.canvas.setPixmap(pixmap.scaled(
            self.contentsRect().size() - QSize(16, 16),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ))

    def _display_rect(self):
        pixmap = self.canvas.pixmap()
        if not pixmap:
            return QRect()
        x = self.canvas.x() + (self.canvas.width() - pixmap.width()) // 2
        y = self.canvas.y() + (self.canvas.height() - pixmap.height()) // 2
        return QRect(x, y, pixmap.width(), pixmap.height())

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton or not self._boxes:
            return super().mousePressEvent(event)
        display = self._display_rect()
        if not display.contains(event.position().toPoint()):
            return
        sx = self._image_size.width() / display.width()
        sy = self._image_size.height() / display.height()
        x = (event.position().x() - display.x()) * sx
        y = (event.position().y() - display.y()) * sy
        # 反向取字段，时间等后绘制字段优先选中。
        for key, (bx, by, bw, bh) in reversed(list(self._boxes.items())):
            if bx <= x <= bx + bw and by <= y <= by + bh:
                self._drag_key = key
                self._drag_offset = (x - bx, y - by)
                self.fieldSelected.emit(key)
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                return

    def mouseMoveEvent(self, event):
        if not self._drag_key or not self._job:
            return super().mouseMoveEvent(event)
        display = self._display_rect()
        if not display.width() or not display.height():
            return
        sx = self._image_size.width() / display.width()
        sy = self._image_size.height() / display.height()
        x = (event.position().x() - display.x()) * sx - self._drag_offset[0]
        y = (event.position().y() - display.y()) * sy - self._drag_offset[1]
        mm_per_px = 25.4 / LABEL_DPI
        paper_w = float(self._job.get("paper_width_mm", LABEL_WIDTH_MM))
        paper_h = float(self._job.get("paper_height_mm", LABEL_HEIGHT_MM))
        self.layoutDragged.emit(self._drag_key, max(0, min(paper_w - 1, x * mm_per_px)),
                                max(0, min(paper_h - 1, y * mm_per_px)))

    def mouseReleaseEvent(self, event):
        if self._drag_key:
            self._drag_key = None
            self.unsetCursor()
            return
        return super().mouseReleaseEvent(event)


class LogRow(QFrame):
    """弹幕瀑布流中的一行卡片。"""

    def __init__(self, rec: dict, on_checked):
        super().__init__()
        self.setObjectName("logRow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 8, 12, 8)
        h.setSpacing(10)

        self.checked = QCheckBox()
        self.checked.setToolTip("勾选后将用于预览与打印")
        self.checked.toggled.connect(lambda checked: on_checked(rec["no"], checked))
        no = QLabel(f"#{rec['no']:04d}")
        no.setObjectName("rowNo")
        no.setFixedWidth(52)
        nick = QLabel(rec["nickname"])
        nick.setObjectName("rowNick")
        nick.setMinimumWidth(110)
        nick.setMaximumWidth(150)
        content = QLabel(rec["content"])
        content.setObjectName("rowContent")
        content.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        tm = QLabel(rec["time_str"])
        tm.setObjectName("rowTime")
        self.tag = QLabel("未打印")
        self.tag.setObjectName("tagWait")
        self.tag.setMinimumWidth(64)
        self.tag.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        h.addWidget(self.checked)
        h.addWidget(no)
        h.addWidget(nick)
        h.addWidget(content, 1)
        h.addWidget(tm)
        h.addWidget(self.tag)

    def set_status(self, text: str, kind: str):
        self.tag.setText(text)
        self.tag.setObjectName(kind)  # tagWait / tagOk / tagErr
        self.tag.style().unpolish(self.tag)
        self.tag.style().polish(self.tag)


# ImageQt 延迟导入，避免 Pillow 缺失时整个模块无法导入（label 模块会在真正渲染时才报错）。
from PIL.ImageQt import ImageQt  # noqa: E402
