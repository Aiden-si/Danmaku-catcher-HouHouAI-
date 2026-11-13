# -*- coding: utf-8 -*-
"""噜噜助手 · 程序入口。

运行:
    pip install -r requirements.txt
    python main.py

所有业务逻辑都在 app/ 包里，这个文件只负责启动。
"""
import sys

from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import QApplication

from app.config import APP_DIR, ICON_PATH
from app.log import purge_douyin_profiles
from app.main_window import MainWindow


def main():
    purge_douyin_profiles()  # 兜底：清掉上次强制退出可能残留的登录会话
    app = QApplication(sys.argv)
    app.setApplicationDisplayName("猴猴助手")
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
