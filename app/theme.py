# -*- coding: utf-8 -*-
"""主题与 QSS 样式。

只负责两件事：定义颜色主题，以及把主题颜色替换进 QSS 模板。
改配色、加样式都在这里做，与界面逻辑完全解耦。
"""
import re

# 深色 / 浅色两套配色。键名会被 QSS 模板里的 @KEY 引用。
THEMES = {
    "dark": dict(BG="#16181d", CARD="#20232b", BORDER="#323641", TEXT="#e9ecf2",
                 SUB="#9097a6", ACCENT="#4c8dff", ACCENT2="#6ba0ff", INPUT="#1a1d24",
                 HOVER="#2a2e38", GREEN="#38d27b", RED="#ff5d6c"),
    "light": dict(BG="#f2f4f8", CARD="#ffffff", BORDER="#e2e5ee", TEXT="#1e2330",
                  SUB="#6b7385", ACCENT="#2f6bff", ACCENT2="#4f82ff", INPUT="#f5f6fa",
                  HOVER="#eaedf4", GREEN="#1faa5e", RED="#e5484d"),
}

QSS_TEMPLATE = """
QMainWindow, QWidget#root { background:@BG; }
QWidget { color:@TEXT; font-family:"Microsoft YaHei UI","Segoe UI",sans-serif; font-size:13px; }
QToolTip { background:@CARD; color:@TEXT; border:1px solid @BORDER; padding:4px 8px; }

QFrame#card { background:@CARD; border:1px solid @BORDER; border-radius:14px; }
QLabel { background:transparent; }
QLabel#logo { font-size:16px; font-weight:700; }
QLabel#cardTitle { font-size:14px; font-weight:600; }
QLabel#sub { color:@SUB; font-size:12px; }
QLabel#stats { color:@SUB; font-size:12px; }
QLabel#empty { color:@SUB; font-size:13px; }

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background:@INPUT; border:1px solid @BORDER; border-radius:9px;
    padding:6px 10px; min-height:22px; selection-background-color:@ACCENT; selection-color:white;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border:1px solid @ACCENT; }
QComboBox QAbstractItemView {
    background:@CARD; color:@TEXT; border:1px solid @BORDER; outline:0;
    selection-background-color:@ACCENT; selection-color:white;
}

QPushButton {
    background:@INPUT; border:1px solid @BORDER; border-radius:9px; padding:7px 14px;
}
QPushButton:hover { background:@HOVER; }
QPushButton#ghost { background:transparent; border:1px solid transparent; font-size:16px; padding:6px 10px; }
QPushButton#ghost:hover { background:@HOVER; }
QPushButton#primary {
    background:@ACCENT; color:white; border:none; border-radius:11px;
    font-size:15px; font-weight:600; padding:10px 26px;
}
QPushButton#primary:hover { background:@ACCENT2; }
QPushButton#primary[state="running"] { background:@RED; }

QCheckBox { spacing:8px; background:transparent; }
QCheckBox::indicator { width:16px; height:16px; border-radius:5px; border:1px solid @BORDER; background:@INPUT; }
QCheckBox::indicator:checked { background:@ACCENT; border:1px solid @ACCENT; }

QListWidget { background:transparent; border:none; outline:0; }
QListWidget::item { background:transparent; border:none; }

QFrame#logRow { background:@INPUT; border:1px solid @BORDER; border-radius:10px; }
QLabel#rowNo { color:@SUB; font-family:Consolas,"Cascadia Mono",monospace; }
QLabel#rowNick { font-weight:600; }
QLabel#rowContent { color:@ACCENT; font-weight:700; }
QLabel#rowTime { color:@SUB; font-size:12px; }
QLabel#tagWait { color:@SUB; font-size:12px; }
QLabel#tagOk { color:@GREEN; font-size:12px; font-weight:600; }
QLabel#tagErr { color:@RED; font-size:12px; font-weight:600; }

QFrame#paper { background:#ffffff; border:1px solid #d6d9e0; border-radius:6px; }
QFrame#paper QLabel { color:#111111; background:transparent; }
QFrame#dash { border:none; border-top:1px dashed #9aa0aa; background:transparent; }

QScrollBar:vertical { background:transparent; width:8px; margin:2px; }
QScrollBar::handle:vertical { background:@BORDER; border-radius:4px; min-height:30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background:transparent; }
QStatusBar { background:transparent; color:@SUB; }
QStatusBar::item { border:none; }
"""


def build_qss(theme: dict) -> str:
    """把 @KEY 形式的占位符替换成主题颜色，返回最终样式表。"""
    # 一次性正则替换：@[KEY] 整体匹配，避免 @ACCENT 先被替换而污染 @ACCENT2。
    def _repl(mo):
        return theme.get(mo.group(1), mo.group(0))

    return re.sub(r"@([A-Z0-9_]+)", _repl, QSS_TEMPLATE)
