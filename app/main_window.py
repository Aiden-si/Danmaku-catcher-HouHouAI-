# -*- coding: utf-8 -*-
"""主窗口：UI 构建 + 业务编排。

这是唯一"粘合"各模块的地方：
    数据源(danmu) → 过滤(danmu.DanmuFilter) → 列表(widgets.LogRow)
    → 预览(widgets.ReceiptPreview + label) → 打印(print.PrintWorker)
    → 日志(log)

新增功能时，优先把"纯逻辑"下沉到对应模块，这里只留 UI 和信号连接。
"""
import csv
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtPrintSupport import QPrinterInfo
from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPushButton, QDoubleSpinBox, QSpinBox, QVBoxLayout, QWidget,
)

from . import log as log_mod
from . import print as print_mod
from . import widgets as widgets_mod
from .config import (
    APP_DIR, FIELD_LABELS, ICON_PATH, LABEL_HEIGHT_MM, LABEL_WIDTH_MM,
    LOG_FIELDS, LOGO_PATH, MAX_ROWS,
)
from .danmu import (
    ConnectionCheckSource, DanmuFilter, DouyinSource, MockSource,
    RoomInputError, parse_room,
)
from .label import merged_layout
from .theme import THEMES, build_qss

try:
    import win32print
except ImportError:
    win32print = None

# 连接状态 → (显示文本, 颜色)
STATES = {
    "idle": ("未连接", "#8b93a1"),
    "running": ("运行中", "#2ecc71"),
    "reconnecting": ("断开 · 重连中…", "#ff5d6c"),
}


def make_card(title=None):
    """创建一个带标题的卡片容器。"""
    card = QFrame()
    card.setObjectName("card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(16, 14, 16, 16)
    lay.setSpacing(10)
    if title:
        t = QLabel(title)
        t.setObjectName("cardTitle")
        lay.addWidget(t)
    return card, lay


def sub_label(text):
    lb = QLabel(text)
    lb.setObjectName("sub")
    lb.setWordWrap(True)
    return lb


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("猴猴助手 · 直播标签打印")
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        self.resize(1260, 800)
        self.setMinimumSize(1120, 720)

        self.dark = True
        self.settings = log_mod.load_settings()
        self.filter = DanmuFilter()
        self.source = None
        self.connection_checker = None
        self.seq = len(log_mod.read_today_rows())  # 编号接着今天已有的日志往下排
        self.stats = {"recv": 0, "hit": 0, "printed": 0, "simulated": 0}
        self.rows = {}                              # no -> LogRow
        self.recs = {}                              # no -> rec
        self.last_rec = None
        self._updating_label_controls = False
        self._paper_unit = "mm"
        self._ensure_label_settings()

        self.worker = print_mod.PrintWorker()
        self.worker.done.connect(self.on_print_done)
        self.worker.start()

        self._build_ui()
        self.apply_theme()
        self.refresh_printers()
        self.apply_filter_config()
        self.update_preview()
        self.update_stats()

    # ── UI 构建 ──────────────────────────────────────────────
    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        main.setContentsMargins(18, 16, 18, 6)
        main.setSpacing(14)

        main.addWidget(self._build_top_bar())

        body = QHBoxLayout()
        body.setSpacing(14)
        body.addWidget(self._build_left_col())
        body.addWidget(self._build_log_card(), 1)
        body.addWidget(self._build_preview_card())
        main.addLayout(body, 1)

        self.statusBar().setSizeGripEnabled(False)
        self.statusBar().showMessage("就绪。演示模式下可直接点击「开始捕获并打印」体验。")

    def _build_top_bar(self):
        top = QFrame()
        top.setObjectName("card")
        h = QHBoxLayout(top)
        h.setContentsMargins(18, 12, 18, 12)
        h.setSpacing(12)

        logo = QWidget()
        logo_lay = QHBoxLayout(logo)
        logo_lay.setContentsMargins(0, 0, 0, 0)
        logo_lay.setSpacing(8)
        self.logo_icon = QLabel()
        if LOGO_PATH.exists():
            pm = QPixmap(str(LOGO_PATH))
            self.logo_icon.setPixmap(pm.scaled(
                34, 34, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        else:
            self.logo_icon.setText("🐵")
        self.logo_icon.setFixedSize(34, 34)
        logo_text = QLabel("猴猴助手")
        logo_text.setObjectName("logo")
        logo_lay.addWidget(self.logo_icon)
        logo_lay.addWidget(logo_text)

        self.room_edit = QLineEdit()
        self.room_edit.setPlaceholderText("粘贴抖音直播间链接或 RoomID，回车即开始…")
        self.room_edit.setClearButtonEnabled(True)
        self.room_edit.setMinimumHeight(40)
        self.room_edit.returnPressed.connect(self._enter_pressed)

        self.dot = widgets_mod.StatusDot()
        self.status_lbl = QLabel("未连接")
        self.status_lbl.setObjectName("sub")
        self.status_lbl.setMinimumWidth(92)

        self.check_btn = QPushButton("检测连接")
        self.check_btn.setToolTip("验证直播间是否能完成弹幕 WebSocket 连接，不会打印小票")
        self.check_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_btn.clicked.connect(self.check_connection)

        self.demo_chk = QCheckBox("演示模式")
        self.demo_chk.setChecked(True)
        self.demo_chk.setToolTip("使用模拟弹幕, 无需真实直播间")

        self.theme_btn = QPushButton("☀")
        self.theme_btn.setObjectName("ghost")
        self.theme_btn.setToolTip("切换深色 / 浅色")
        self.theme_btn.clicked.connect(self.toggle_theme)

        self.main_btn = QPushButton("▶  开始捕获并打印")
        self.main_btn.setObjectName("primary")
        self.main_btn.setProperty("state", "idle")
        self.main_btn.setMinimumSize(210, 46)
        self.main_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.main_btn.clicked.connect(self.toggle_capture)

        h.addWidget(logo)
        h.addSpacing(8)
        h.addWidget(self.room_edit, 1)
        h.addWidget(self.dot)
        h.addWidget(self.status_lbl)
        h.addWidget(self.check_btn)
        h.addWidget(self.demo_chk)
        h.addWidget(self.theme_btn)
        h.addWidget(self.main_btn)
        return top

    def _build_left_col(self):
        w = QWidget()
        w.setFixedWidth(330)
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(14)

        # 打印机卡片
        pc, pl = make_card("🖨  打印机")
        self.printer_combo = QComboBox()
        self.printer_combo.currentTextChanged.connect(self.update_printer_connection)
        pl.addWidget(self.printer_combo)
        connection_row = QHBoxLayout()
        self.printer_dot = widgets_mod.StatusDot()
        self.printer_status_lbl = QLabel("打印机：未连接")
        self.printer_status_lbl.setObjectName("sub")
        connection_row.addWidget(self.printer_dot)
        connection_row.addWidget(self.printer_status_lbl)
        connection_row.addStretch(1)
        pl.addLayout(connection_row)
        row = QHBoxLayout()
        b_refresh = QPushButton("刷新列表")
        b_test = QPushButton("测试打印")
        self.b_print_selected = QPushButton("立即打印")
        b_refresh.clicked.connect(self.refresh_printers)
        b_test.clicked.connect(self.test_print)
        self.b_print_selected.clicked.connect(self.print_selected)
        row.addWidget(b_refresh)
        row.addWidget(b_test)
        row.addWidget(self.b_print_selected)
        pl.addLayout(row)
        pl.addWidget(sub_label("静默输出标签位图。请把 HPRT 驱动的纸张尺寸设为与右侧预览一致。"))
        lay.addWidget(pc)

        # 过滤规则卡片
        fc, fl = make_card("🎯  抓取规则")
        fl.addWidget(sub_label("规则用逗号分隔；留空或“全部”= 全部保留。支持：数字、汉字、字母。"))
        self.kw_edit = QLineEdit("全部")
        self.kw_edit.setPlaceholderText("例如: 数字,汉字,666")
        fl.addWidget(self.kw_edit)
        lay.addWidget(fc)
        lay.addStretch(1)

        self.kw_edit.textChanged.connect(self.apply_filter_config)
        return w

    def _build_log_card(self):
        card, lay = make_card()
        head = QHBoxLayout()
        t = QLabel("📡  实时弹幕")
        t.setObjectName("cardTitle")
        self.stats_lbl = QLabel()
        self.stats_lbl.setObjectName("stats")
        head.addWidget(t)
        head.addStretch(1)
        head.addWidget(self.stats_lbl)
        lay.addLayout(head)

        self.empty_lbl = QLabel("还没有合格弹幕\n点击右上角「开始捕获并打印」")
        self.empty_lbl.setObjectName("empty")
        self.empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.empty_lbl, 1)

        self.list = QListWidget()
        self.list.setSpacing(4)
        self.list.setSelectionMode(QListWidget.SelectionMode.NoSelection)
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.hide()
        lay.addWidget(self.list, 1)

        foot = QHBoxLayout()
        b_clear = QPushButton("清空显示")
        b_clear.clicked.connect(self.clear_list)
        b_export = QPushButton("⬇  导出今日打印日志 (Excel/CSV)")
        b_export.clicked.connect(self.export_logs)
        foot.addWidget(b_clear)
        foot.addStretch(1)
        foot.addWidget(b_export)
        lay.addLayout(foot)
        return card

    def _build_preview_card(self):
        card, lay = make_card("🧾  小票预览")
        card.setFixedWidth(340)
        self.preview = widgets_mod.ReceiptPreview()
        self.preview.fieldSelected.connect(self.select_layout_field)
        self.preview.layoutDragged.connect(self.move_layout_field)
        lay.addWidget(self.preview, alignment=Qt.AlignmentFlag.AlignHCenter)

        lay.addWidget(sub_label("商家名称（自动保存）"))
        self.merchant_edit = QLineEdit(self.settings.get("merchant", "测试商户"))
        self.merchant_edit.setPlaceholderText("例如：弹印商户")
        lay.addWidget(self.merchant_edit)
        lay.addWidget(sub_label("纸张尺寸（预览与打印使用相同尺寸）"))
        paper_row = QHBoxLayout()
        self.paper_width_spin = QDoubleSpinBox()
        self.paper_width_spin.setRange(1, 150)
        self.paper_width_spin.setDecimals(1)
        self.paper_width_spin.setPrefix("宽 ")
        self.paper_height_spin = QDoubleSpinBox()
        self.paper_height_spin.setRange(1, 150)
        self.paper_height_spin.setDecimals(1)
        self.paper_height_spin.setPrefix("高 ")
        self.paper_unit_combo = QComboBox()
        self.paper_unit_combo.addItems(["毫米 (mm)", "厘米 (cm)"])
        paper_row.addWidget(self.paper_width_spin)
        paper_row.addWidget(self.paper_height_spin)
        paper_row.addWidget(self.paper_unit_combo)
        lay.addLayout(paper_row)
        padding_row = QHBoxLayout()
        padding_row.addWidget(sub_label("上下安全边距"))
        self.vertical_padding_spin = QDoubleSpinBox()
        self.vertical_padding_spin.setRange(1.0, 6.0)
        self.vertical_padding_spin.setDecimals(1)
        self.vertical_padding_spin.setSuffix(" mm")
        padding_row.addWidget(self.vertical_padding_spin)
        lay.addLayout(padding_row)
        lay.addWidget(sub_label("拖拽预览中的文字可调整位置；可为每一项设置字号和加粗。"))
        style_row = QHBoxLayout()
        self.layout_field_combo = QComboBox()
        for key, label in FIELD_LABELS.items():
            self.layout_field_combo.addItem(label, key)
        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(5, 48)
        self.font_size_spin.setSuffix(" pt")
        self.font_bold_chk = QCheckBox("加粗")
        style_row.addWidget(self.layout_field_combo, 1)
        style_row.addWidget(self.font_size_spin)
        style_row.addWidget(self.font_bold_chk)
        lay.addLayout(style_row)
        type_row = QHBoxLayout()
        self.font_family_combo = QComboBox()
        self.font_family_combo.addItems(["微软雅黑", "黑体", "宋体", "楷体"])
        self.align_combo = QComboBox()
        self.align_combo.addItem("自动对齐", "auto")
        self.align_combo.addItem("左对齐", "left")
        self.align_combo.addItem("居中", "center")
        self.align_combo.addItem("右对齐", "right")
        self.line_spacing_spin = QDoubleSpinBox()
        self.line_spacing_spin.setRange(0.0, 4.0)
        self.line_spacing_spin.setSingleStep(0.1)
        self.line_spacing_spin.setDecimals(1)
        self.line_spacing_spin.setSuffix(" mm 行距")
        type_row.addWidget(self.font_family_combo)
        type_row.addWidget(self.align_combo)
        lay.addLayout(type_row)
        lay.addWidget(self.line_spacing_spin)
        lay.addWidget(sub_label("勾选左侧弹幕后，预览取勾选集合中的第一条；立即打印会逐条打印所有勾选项。"))
        lay.addStretch(1)

        self.merchant_edit.textChanged.connect(self.on_merchant_changed)
        self.paper_width_spin.valueChanged.connect(self.on_paper_size_changed)
        self.paper_height_spin.valueChanged.connect(self.on_paper_size_changed)
        self.paper_unit_combo.currentIndexChanged.connect(self.on_paper_unit_changed)
        self.vertical_padding_spin.valueChanged.connect(self.on_vertical_padding_changed)
        self.layout_field_combo.currentIndexChanged.connect(self.load_layout_controls)
        self.font_size_spin.valueChanged.connect(self.on_layout_style_changed)
        self.font_bold_chk.toggled.connect(self.on_layout_style_changed)
        self.font_family_combo.currentTextChanged.connect(self.on_layout_style_changed)
        self.align_combo.currentIndexChanged.connect(self.on_layout_style_changed)
        self.line_spacing_spin.valueChanged.connect(self.on_layout_style_changed)
        self._load_paper_controls()
        self.load_layout_controls()
        return card

    # ── 主题 ────────────────────────────────────────────────
    def apply_theme(self):
        QApplication.instance().setStyleSheet(build_qss(THEMES["dark" if self.dark else "light"]))
        self.theme_btn.setText("☀" if self.dark else "🌙")

    def toggle_theme(self):
        self.dark = not self.dark
        self.apply_theme()

    # ── 连接控制 ────────────────────────────────────────────
    def _enter_pressed(self):
        if not self.source:
            self.start_capture()

    def toggle_capture(self):
        if self.source:
            self.stop_capture()
        else:
            self.start_capture()

    def start_capture(self):
        text = self.room_edit.text().strip()
        demo = self.demo_chk.isChecked()
        if not demo and not text:
            self.show_msg("请先粘贴直播间链接或 RoomID，或勾选「演示模式」")
            self.room_edit.setFocus()
            return
        self.apply_filter_config()
        self.filter.reset()
        try:
            room = parse_room(text) if (text and not demo) else "demo"
        except RoomInputError as exc:
            self.show_msg(str(exc))
            self.room_edit.setFocus()
            return
        src = MockSource(room) if demo else DouyinSource(room)
        src.message.connect(self.on_message)
        src.status.connect(self.set_status)
        src.log.connect(self.show_msg)
        src.finished.connect(self.on_source_finished)
        self.source = src
        src.start()
        self._set_button_running(True)

    def check_connection(self):
        if self.source:
            self.show_msg("当前正在捕获，状态灯已显示实际连接状态。")
            return
        if self.demo_chk.isChecked():
            self.show_msg("请先取消勾选「演示模式」，再检测真实抖音直播间。")
            return
        try:
            room = parse_room(self.room_edit.text())
        except RoomInputError as exc:
            self.show_msg(str(exc))
            self.room_edit.setFocus()
            return
        if self.connection_checker and self.connection_checker.isRunning():
            return
        self.check_btn.setEnabled(False)
        self.check_btn.setText("检测中…")
        self.status_lbl.setText("检测连接中…")
        self.dot.set_color("#f5a524")
        checker = ConnectionCheckSource(room)
        checker.checked.connect(self.on_connection_checked)
        checker.finished.connect(self.on_connection_check_finished)
        self.connection_checker = checker
        checker.start()

    def on_connection_checked(self, ok: bool, detail: str):
        self.status_lbl.setText("连接正常" if ok else "连接失败")
        self.dot.set_color("#2ecc71" if ok else "#ff5d6c")
        self.show_msg(detail)

    def on_connection_check_finished(self):
        self.check_btn.setEnabled(True)
        self.check_btn.setText("检测连接")
        checker = self.connection_checker
        self.connection_checker = None
        if checker:
            checker.deleteLater()

    def stop_capture(self):
        src, self.source = self.source, None
        if src:
            for sig in (src.message, src.status, src.log, src.finished):
                try:
                    sig.disconnect()
                except TypeError:
                    pass
            src.stop()
            src.wait(2000)
        self.set_status("idle")
        self._set_button_running(False)

    def on_source_finished(self):
        src = self.sender()
        if src is self.source:        # 数据源自己退出了 (如未接入的真实源)
            reason = src.reason
            self.stop_capture()
            if reason:
                self.show_msg(reason)

    def _set_button_running(self, running: bool):
        self.main_btn.setText("■  停止" if running else "▶  开始捕获并打印")
        self.main_btn.setProperty("state", "running" if running else "idle")
        self.main_btn.style().unpolish(self.main_btn)
        self.main_btn.style().polish(self.main_btn)

    def set_status(self, state: str):
        text, color = STATES.get(state, STATES["idle"])
        self.status_lbl.setText(text)
        self.dot.set_color(color)

    def show_msg(self, text: str):
        self.statusBar().showMessage(text, 6000)

    # ── 弹幕处理主流程 ──────────────────────────────────────
    def apply_filter_config(self, *_):
        self.filter.configure(self.kw_edit.text())

    def on_message(self, msg: dict):
        self.stats["recv"] += 1
        ok, _reason = self.filter.check(msg)
        if not ok:
            self.update_stats()
            return
        self.stats["hit"] += 1
        self.seq += 1
        rec = {"no": self.seq, "user_id": msg["user_id"], "nickname": msg["nickname"],
               "content": msg["content"], "ts": msg["ts"],
               "time_str": msg["ts"].strftime("%H:%M:%S")}
        self.recs[rec["no"]] = rec
        self.add_log_row(rec)
        self.update_stats()

    def add_log_row(self, rec: dict):
        if self.list.isHidden():
            self.empty_lbl.hide()
            self.list.show()
        row = widgets_mod.LogRow(rec, self.on_row_checked)
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, rec["no"])
        item.setSizeHint(QSize(0, 46))
        self.list.insertItem(0, item)             # 最新在最上
        self.list.setItemWidget(item, row)
        self.rows[rec["no"]] = row
        while self.list.count() > MAX_ROWS:
            old = self.list.takeItem(self.list.count() - 1)
            old_no = old.data(Qt.ItemDataRole.UserRole)
            self.rows.pop(old_no, None)
            self.recs.pop(old_no, None)

    def on_row_checked(self, _no: int, _checked: bool):
        self.update_preview()

    def selected_records(self) -> list[dict]:
        """按列表视觉顺序取勾选项；第一项就是预览数据源。"""
        selected = []
        for index in range(self.list.count()):
            item = self.list.item(index)
            no = item.data(Qt.ItemDataRole.UserRole)
            row = self.rows.get(no)
            rec = self.recs.get(no)
            if row and rec and row.checked.isChecked():
                selected.append(rec)
        return selected

    def clear_list(self):
        self.list.clear()
        self.rows.clear()
        self.recs.clear()
        self.last_rec = None
        self.list.hide()
        self.empty_lbl.show()
        self.update_preview()

    def update_stats(self):
        s = self.stats
        self.stats_lbl.setText(
            f"收到 {s['recv']}  ·  合格 {s['hit']}  ·  已出票 {s['printed']}  ·  模拟 {s['simulated']}"
        )

    # ── 小票 / 打印 ─────────────────────────────────────────
    def _ensure_label_settings(self):
        self.settings["paper_width_mm"] = float(self.settings.get("paper_width_mm", LABEL_WIDTH_MM))
        self.settings["paper_height_mm"] = float(self.settings.get("paper_height_mm", LABEL_HEIGHT_MM))
        self.settings["vertical_padding_mm"] = float(self.settings.get("vertical_padding_mm", 2.0))
        self.settings["label_layout"] = merged_layout(self.settings.get("label_layout"))

    def _load_paper_controls(self):
        if not hasattr(self, "paper_width_spin"):
            return
        self._updating_label_controls = True
        factor = 10 if self._paper_unit == "cm" else 1
        self.paper_width_spin.setValue(self.settings["paper_width_mm"] / factor)
        self.paper_height_spin.setValue(self.settings["paper_height_mm"] / factor)
        self.vertical_padding_spin.setValue(self.settings["vertical_padding_mm"])
        self._updating_label_controls = False

    def on_paper_unit_changed(self, index: int):
        if self._updating_label_controls:
            return
        self._paper_unit = "cm" if index == 1 else "mm"
        self._load_paper_controls()

    def on_paper_size_changed(self, _value):
        if self._updating_label_controls:
            return
        factor = 10 if self._paper_unit == "cm" else 1
        self.settings["paper_width_mm"] = round(self.paper_width_spin.value() * factor, 2)
        self.settings["paper_height_mm"] = round(self.paper_height_spin.value() * factor, 2)
        log_mod.save_settings(self.settings)
        self.update_preview()

    def on_vertical_padding_changed(self, value):
        if self._updating_label_controls:
            return
        self.settings["vertical_padding_mm"] = round(float(value), 1)
        log_mod.save_settings(self.settings)
        self.update_preview()

    def select_layout_field(self, key: str):
        index = self.layout_field_combo.findData(key)
        if index >= 0:
            self.layout_field_combo.setCurrentIndex(index)

    def load_layout_controls(self, *_):
        if not hasattr(self, "layout_field_combo"):
            return
        key = self.layout_field_combo.currentData()
        if not key:
            return
        spec = self.settings["label_layout"][key]
        self._updating_label_controls = True
        self.font_size_spin.setValue(int(spec["size"]))
        self.font_bold_chk.setChecked(bool(spec["bold"]))
        self.font_family_combo.setCurrentText(str(spec.get("font", "微软雅黑")))
        align_index = self.align_combo.findData(str(spec.get("align", "auto")))
        self.align_combo.setCurrentIndex(max(0, align_index))
        self.line_spacing_spin.setValue(float(spec.get("line_spacing", 0.4)))
        self._updating_label_controls = False

    def on_layout_style_changed(self, *_):
        if self._updating_label_controls:
            return
        key = self.layout_field_combo.currentData()
        if not key:
            return
        spec = self.settings["label_layout"][key]
        spec["size"] = self.font_size_spin.value()
        spec["bold"] = self.font_bold_chk.isChecked()
        spec["font"] = self.font_family_combo.currentText()
        spec["align"] = self.align_combo.currentData()
        spec["line_spacing"] = round(self.line_spacing_spin.value(), 1)
        log_mod.save_settings(self.settings)
        self.update_preview()

    def move_layout_field(self, key: str, x_mm: float, y_mm: float):
        spec = self.settings["label_layout"][key]
        spec["x"] = round(x_mm, 2)
        spec["y"] = round(y_mm, 2)
        log_mod.save_settings(self.settings)
        self.update_preview()

    def update_preview(self):
        selected = self.selected_records()
        r = selected[0] if selected else {
            "no": 0, "nickname": "请选择一条弹幕", "content": "", "user_id": "preview",
        }
        self.preview.set_job(self.make_job(r, print_time=datetime.now(), preview=True))

    def on_merchant_changed(self, text: str):
        self.settings["merchant"] = text.strip()
        log_mod.save_settings(self.settings)
        self.update_preview()

    def make_job(self, rec: dict, print_time: datetime | None = None, preview=False) -> dict:
        when = print_time or datetime.now()
        return {
            "no": rec["no"], "user_id": rec["user_id"], "nickname": rec["nickname"],
            "content": rec["content"], "time": when.strftime("%Y-%m-%d %H:%M:%S"),
            "merchant": self.merchant_edit.text().strip() or "未命名商户",
            "printer": self.printer_combo.currentText(),
            "dry_run": self.demo_chk.isChecked() and not preview,
            "paper_width_mm": self.settings["paper_width_mm"],
            "paper_height_mm": self.settings["paper_height_mm"],
            "vertical_padding_mm": self.settings["vertical_padding_mm"],
            "layout": merged_layout(self.settings["label_layout"]),
        }

    def dispatch_print(self, rec: dict, print_time: datetime | None = None, force_real=False):
        job = self.make_job(rec, print_time)
        if force_real:
            job["dry_run"] = False
        self.worker.submit(job)

    def on_print_done(self, no: int, ok: bool, msg: str):
        if no == 0:                                      # 测试打印
            self.show_msg(("✓ 测试打印已发送" if ok else "✗ " + msg))
            return
        row, rec = self.rows.get(no), self.recs.get(no)
        text = ("✓ 模拟出票" if msg == "模拟出票" else "✓ 已出票") if ok else "✗ 失败"
        if row:
            row.set_status(text, "tagOk" if ok else "tagErr")
        if not ok:
            self.show_msg(msg)
        else:
            if msg == "模拟出票":
                self.stats["simulated"] += 1
            else:
                self.stats["printed"] += 1
            self.update_stats()
        if rec:
            log_mod.append_log([no, rec["ts"].strftime("%Y-%m-%d %H:%M:%S"), rec["user_id"],
                                rec["nickname"], rec["content"], text.lstrip("✓✗ ")])

    def refresh_printers(self):
        cur = self.printer_combo.currentText()
        self.printer_combo.clear()
        names = QPrinterInfo.availablePrinterNames()
        if names:
            self.printer_combo.addItems(names)
            target = cur if cur in names else QPrinterInfo.defaultPrinterName()
            idx = self.printer_combo.findText(target)
            self.printer_combo.setCurrentIndex(max(idx, 0))
        else:
            self.printer_combo.addItem("（未检测到打印机）")
        self.update_printer_connection()

    def update_printer_connection(self, _name=None):
        name = self.printer_combo.currentText() if hasattr(self, "printer_combo") else ""
        connected, detail = self._printer_is_connected(name)
        self.printer_dot.set_color("#38d27b" if connected else "#ff5d6c")
        self.printer_status_lbl.setText("打印机：" + ("已连接" if connected else "未连接"))
        self.printer_status_lbl.setToolTip(detail)

    @staticmethod
    def _printer_is_connected(name: str) -> tuple[bool, str]:
        if not name or name.startswith("（"):
            return False, "没有检测到已安装的 Windows 打印机。"
        if not win32print:
            # 非 Windows / 未安装 pywin32 时，Qt 能列出即表示可选择，但无法确认在线状态。
            return True, "已检测到打印机；安装 pywin32 后可读取 Windows 在线状态。"
        handle = None
        try:
            handle = win32print.OpenPrinter(name)
            info = win32print.GetPrinter(handle, 2)
            status = int(info.get("Status", 0))
            offline_flags = ("PRINTER_STATUS_OFFLINE", "PRINTER_STATUS_ERROR", "PRINTER_STATUS_PAPER_OUT",
                             "PRINTER_STATUS_NOT_AVAILABLE", "PRINTER_STATUS_DOOR_OPEN",
                             "PRINTER_STATUS_USER_INTERVENTION_REQUIRED")
            bad = 0
            for flag in offline_flags:
                bad |= int(getattr(win32print, flag, 0))
            if status & bad:
                return False, f"Windows 报告打印机不可用（状态码 {status}）。"
            return True, "Windows 已安装且打印机未报告离线或错误状态。"
        except Exception as exc:  # noqa: BLE001
            return False, f"无法打开打印机：{exc}"
        finally:
            if handle:
                try:
                    win32print.ClosePrinter(handle)
                except Exception:
                    pass

    def test_print(self):
        name = self.printer_combo.currentText()
        if not name or name.startswith("（"):
            QMessageBox.warning(self, "测试打印", "未检测到可用的打印机。")
            return
        connected, detail = self._printer_is_connected(name)
        if not connected:
            QMessageBox.warning(self, "测试打印", "打印机未连接。\n" + detail)
            return
        rec = {"no": 0, "user_id": "test", "nickname": "张三", "content": "666"}
        job = self.make_job(rec, datetime.now())
        job.update({"merchant": "测试商户", "dry_run": False})
        self.worker.submit(job)
        self.show_msg("测试标签已静默发送到打印机…")

    def print_selected(self):
        selected = self.selected_records()
        if not selected:
            QMessageBox.information(self, "立即打印", "请先勾选至少一条弹幕。")
            return
        if not self.demo_chk.isChecked():
            name = self.printer_combo.currentText()
            if not name or name.startswith("（"):
                QMessageBox.warning(self, "立即打印", "未检测到可用的打印机。")
                return
            connected, detail = self._printer_is_connected(name)
            if not connected:
                QMessageBox.warning(self, "立即打印", "打印机未连接。\n" + detail)
                return
        print_time = datetime.now()
        for rec in selected:
            row = self.rows.get(rec["no"])
            if row:
                row.set_status("打印中", "tagWait")
            self.dispatch_print(rec, print_time)
        self.show_msg(f"已提交 {len(selected)} 条标签；每条将独立打印。")

    # ── 导出 ────────────────────────────────────────────────
    def export_logs(self):
        rows = log_mod.read_today_rows()
        if not rows:
            QMessageBox.information(self, "导出日志", "今天还没有打印记录。")
            return
        default = str(Path.home() / f"弹幕打印日志_{datetime.now():%Y-%m-%d}.csv")
        path, _ = QFileDialog.getSaveFileName(
            self, "导出今日打印日志", default, "CSV 文件 (*.csv);;Excel 工作簿 (*.xlsx)")
        if not path:
            return
        try:
            if path.lower().endswith(".xlsx"):
                try:
                    import openpyxl
                except ImportError:
                    QMessageBox.warning(self, "导出日志",
                                        "导出 Excel 需要 openpyxl:\npip install openpyxl\n\n也可以改选 CSV 格式。")
                    return
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = "打印日志"
                ws.append(LOG_FIELDS)
                for r in rows:
                    ws.append(r)
                for col, wd in zip("ABCDEF", (8, 20, 12, 18, 24, 12)):
                    ws.column_dimensions[col].width = wd
                wb.save(path)
            else:
                with open(path, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f)
                    w.writerow(LOG_FIELDS)
                    w.writerows(rows)
            self.show_msg(f"已导出 {len(rows)} 条记录 → {path}")
        except OSError as e:
            QMessageBox.critical(self, "导出日志", f"导出失败: {e}")

    # ── 退出清理 ────────────────────────────────────────────
    def closeEvent(self, e):
        if self.connection_checker:
            self.connection_checker.stop()
            self.connection_checker.wait(2000)
        self.stop_capture()
        self.worker.shutdown()
        log_mod.purge_douyin_profiles()
        super().closeEvent(e)
