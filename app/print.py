# -*- coding: utf-8 -*-
"""打印引擎：后台串行打印队列 + Windows GDI 静默输出。

- print_label_job：把标签位图静默打印到指定打印机（不生成 PDF、不调阅读器）。
- PrintWorker：QThread 队列，串行处理打印任务，避免卡 UI / 乱序。

换打印方式（例如走 ESC/POS 直发、或换别的标签机协议）只需改 print_label_job。
"""
import queue
import time

from PyQt6.QtCore import QThread, pyqtSignal

try:  # Windows 原生标签打印（GDI + 已安装的打印机驱动）
    import win32con
    import win32print
    import win32ui
except ImportError:
    win32con = win32print = win32ui = None

try:
    from PIL import ImageWin
except ImportError:
    ImageWin = None

from . import label as label_mod


def print_label_job(job: dict):
    """静默打印自定义尺寸标签。"""
    if job["dry_run"]:
        time.sleep(0.1)
        return True, "模拟出票"
    if not all((win32print, win32ui, win32con, ImageWin)):
        return False, "标签打印需要 pywin32 和 Pillow"
    try:
        image = label_mod.make_label_image(job)
        dc = win32ui.CreateDC()
        dc.CreatePrinterDC(job["printer"])
        try:
            printable_width = dc.GetDeviceCaps(win32con.HORZRES)
            printable_height = dc.GetDeviceCaps(win32con.VERTRES)
            if printable_width <= 0 or printable_height <= 0:
                raise RuntimeError("打印机没有返回可打印区域")
            dc.StartDoc("LuLu Assistant Label")
            try:
                dc.StartPage()
                # 以当前驱动配置的可打印区域为边界绘制，绝不溢出纸张。
                ImageWin.Dib(image).draw(
                    dc.GetHandleOutput(), (0, 0, printable_width, printable_height)
                )
                dc.EndPage()
            finally:
                dc.EndDoc()
        finally:
            dc.DeleteDC()
        return True, "已出票"
    except Exception as exc:  # noqa: BLE001
        return False, f"打印失败: {exc}"


class PrintWorker(QThread):
    """后台串行打印队列。"""

    done = pyqtSignal(int, bool, str)

    def __init__(self):
        super().__init__()
        self._q = queue.Queue()

    def submit(self, job: dict):
        self._q.put(job)

    def shutdown(self):
        self._q.put(None)
        self.wait(2000)

    def run(self):
        while True:
            job = self._q.get()
            if job is None:
                break
            ok, msg = print_label_job(job)
            self.done.emit(job["no"], ok, msg)
