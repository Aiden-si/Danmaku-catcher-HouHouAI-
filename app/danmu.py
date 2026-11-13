# -*- coding: utf-8 -*-
"""弹幕数据源与过滤引擎。

数据源：所有源都继承 DanmuSource（QThread），只通过三个信号和界面通信：
    message(dict): {"user_id", "nickname", "content", "ts"}
    status(str):   "idle" | "running" | "reconnecting"
    log(str):      状态栏提示

新增一个数据源（例如快手、B站），只需继承 DanmuSource 实现 run()，
然后在 main_window.start_capture() 里加一个分支即可。

过滤引擎：DanmuFilter 决定一条弹幕是否"命中抓取规则"。
"""
import random
import re
import threading
import time
from datetime import datetime
from urllib.parse import unquote

from PyQt6.QtCore import QThread, pyqtSignal

from .config import DOUYIN_FETCHER_DIR


class DanmuSource(QThread):
    """所有数据源共用的基类。"""

    message = pyqtSignal(dict)
    status = pyqtSignal(str)
    log = pyqtSignal(str)

    def __init__(self, room: str):
        super().__init__()
        self.room = room
        self.reason = ""
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()


class MockSource(DanmuSource):
    """演示用：随机产生弹幕，并在约 25 秒后模拟一次断线重连。"""

    NICKS = ["小鹿乱撞", "阿杰", "奶茶不加糖", "夜猫子", "Lucky", "大白兔", "风清扬", "糖醋排骨",
             "小明同学", "柠檬茶", "打工人", "星河", "momo", "老王", "橘子汽水", "半夏", "阿狸",
             "可乐鸡翅", "海盐", "小确幸"]
    POOL = ["1", "1", "1", "666", "666", "抽奖", "扣1", "主播好", "来了", "多少钱", "1111",
            "怎么买", "抽奖抽奖", "6", "好看"]

    def run(self):
        users = [(f"u{10000 + i}", f"{random.choice(self.NICKS)}{random.randint(1, 99)}")
                 for i in range(300)]
        self.log.emit(f"演示模式已连接 (Room: {self.room})")
        self.status.emit("running")
        t0, dropped = time.time(), False
        while not self._stop.is_set():
            if not dropped and time.time() - t0 > 25:
                dropped = True
                self.status.emit("reconnecting")
                self.log.emit("模拟断线, 正在重连…")
                if self._stop.wait(2.5):
                    break
                self.status.emit("running")
                self.log.emit("重连成功")
            if self._stop.wait(random.uniform(0.5, 1.5)):
                break
            uid, nick = random.choice(users)
            self.message.emit({"user_id": uid, "nickname": nick,
                               "content": random.choice(self.POOL), "ts": datetime.now()})
        self.status.emit("idle")


class DouyinSource(DanmuSource):
    """通过本机 Chromium 会话监听抖音网页直播间的 WebSocket 弹幕。"""

    def run(self):
        import sys  # noqa: F401  (延迟导入，保持模块顶部整洁)

        if not DOUYIN_FETCHER_DIR.is_dir():
            self.reason = "抖音采集组件缺失：请重新解压完整项目后再启动。"
            self.log.emit(self.reason)
            self.status.emit("idle")
            return

        # 上游组件使用顶层导入（liveMan.py / protobuf），只在真正连接时加入路径。
        vendor_path = str(DOUYIN_FETCHER_DIR)
        if vendor_path not in sys.path:
            sys.path.insert(0, vendor_path)
        try:
            from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
            from liveMan import DouyinLiveWebFetcher
        except ImportError:
            self.reason = "缺少 Playwright：请执行 pip install -r requirements.txt，然后执行 python -m playwright install chromium"
            self.log.emit(self.reason)
            self.status.emit("idle")
            return
        try:
            announced = False

            def on_chat(user_id, nickname, content):
                if not self._stop.is_set():
                    self.message.emit({
                        "user_id": str(user_id), "nickname": str(nickname),
                        "content": str(content), "ts": datetime.now(),
                    })

            def on_state(state, detail=""):
                if state == "error" and detail and not self._stop.is_set():
                    self.log.emit(f"弹幕帧解析异常：{detail}")

            from .log import run_profile_dir

            parser = DouyinLiveWebFetcher(self.room, on_chat=on_chat, on_state=on_state)
            profile_dir = run_profile_dir()
            with sync_playwright() as playwright:
                context = playwright.chromium.launch_persistent_context(
                    str(profile_dir), headless=False, no_viewport=True,
                )
                page = context.pages[0] if context.pages else context.new_page()

                def on_websocket(ws):
                    nonlocal announced
                    if "webcast" not in ws.url:
                        return
                    if not announced:
                        announced = True
                        self.status.emit("running")
                        self.log.emit(f"已连接抖音直播间（RoomID: {self.room}）")

                    def on_frame(payload):
                        try:
                            parser.process_websocket_frame(payload)
                        except Exception as exc:
                            # 网页也会产生非弹幕帧；只提示，不中断浏览器连接。
                            if not self._stop.is_set():
                                self.log.emit(f"弹幕帧未解析：{exc}")

                    ws.on("framereceived", on_frame)
                    ws.on("close", lambda: (not self._stop.is_set()) and self.status.emit("reconnecting"))

                page.on("websocket", on_websocket)
                self.log.emit("已打开抖音网页，请在浏览器窗口中扫码登录；登录状态只保存在本机。")
                try:
                    page.goto(f"https://live.douyin.com/{self.room}", wait_until="domcontentloaded", timeout=30000)
                except PlaywrightTimeoutError:
                    self.log.emit("网页加载较慢，浏览器仍在继续加载；完成登录后请稍候。")
                while not self._stop.wait(0.25):
                    page.wait_for_timeout(1)
                context.close()
        except Exception as exc:
            if not self._stop.is_set():
                self.reason = f"连接抖音直播间失败：{exc}"
                self.log.emit(self.reason)
                self.status.emit("idle")


class ConnectionCheckSource(QThread):
    """用同一浏览器会话验证网页直播间能否建立 WebSocket，不抓取也不打印。"""

    checked = pyqtSignal(bool, str)

    def __init__(self, room: str):
        super().__init__()
        self.room = room
        self._stop = threading.Event()

    def stop(self):
        self._stop.set()

    def run(self):
        import sys  # noqa: F401

        try:
            from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
            succeeded = False

            from .log import run_profile_dir

            profile_dir = run_profile_dir()
            with sync_playwright() as playwright:
                context = playwright.chromium.launch_persistent_context(
                    str(profile_dir), headless=False, no_viewport=True,
                )
                page = context.pages[0] if context.pages else context.new_page()

                def on_websocket(ws):
                    nonlocal succeeded
                    if "webcast" in ws.url and not succeeded:
                        succeeded = True
                        self.checked.emit(True, f"连接成功：直播间 {self.room} 已建立 WebSocket。")
                        self._stop.set()

                page.on("websocket", on_websocket)
                try:
                    page.goto(f"https://live.douyin.com/{self.room}", wait_until="domcontentloaded", timeout=30000)
                except PlaywrightTimeoutError:
                    pass
                deadline = time.monotonic() + 90
                while not self._stop.is_set() and time.monotonic() < deadline:
                    page.wait_for_timeout(250)
                if not succeeded and not self._stop.is_set():
                    self.checked.emit(False, "未监听到直播 WebSocket。请在已打开的浏览器中完成扫码登录后重试。")
                context.close()
        except Exception as exc:
            if not self._stop.is_set():
                self.checked.emit(False, f"连接失败：{exc}")


class RoomInputError(ValueError):
    """用户输入不是可用于桌面 WebSocket 连接的直播间地址。"""


def parse_room(text: str) -> str:
    """提取网页版直播间 ID；明确拒绝只能由手机抖音 App 解析的分享口令。"""
    text = unquote(text or "").replace("\u200b", "").strip()
    # 允许把微信消息全文粘贴进来，只要其中包含网页版地址即可。
    m = re.search(r"(?:https?://)?live\.douyin\.com/(\d{6,})", text, re.I)
    if not m:
        m = re.search(r"(?:[?&]room_id=|\broom_id\s*[=:]\s*)(\d{6,})", text, re.I)
    if m:
        return m.group(1)
    if re.fullmatch(r"\d{6,}", text):
        return text
    if ("口令" in text or "长按复" in text or "打开鬦愔" in text
            or re.search(r"[bB]{2}[A-Za-z0-9]{8,}[bB]{2}", text)):
        raise RoomInputError(
            "这是一段手机抖音/极速版分享口令，桌面网页端无法把它还原成直播间 ID。"
            "请在电脑浏览器打开该直播间后，复制地址栏中的 "
            "https://live.douyin.com/数字ID 再粘贴。"
        )
    raise RoomInputError("请输入网页版直播间链接（https://live.douyin.com/数字ID）或纯数字 RoomID。")


class DanmuFilter:
    """抓取规则过滤引擎。"""

    def __init__(self):
        self.rules = ["全部"]

    def configure(self, rule_text: str):
        rules = [part.strip() for part in re.split(r"[,，]", rule_text or "") if part.strip()]
        self.rules = ["全部"] if not rules or "全部" in rules else rules

    def reset(self):
        pass

    def check(self, msg: dict):
        content = msg["content"].strip()
        if "全部" in self.rules:
            return True, ""
        for rule in self.rules:
            if rule == "数字" and re.search(r"\d", content):
                return True, ""
            if rule == "汉字" and re.search(r"[\u4e00-\u9fa5]", content):
                return True, ""
            if rule == "字母" and re.search(r"[A-Za-z]", content):
                return True, ""
            if rule not in {"数字", "汉字", "字母"} and rule in content:
                return True, ""
        return False, "未命中筛选规则"
