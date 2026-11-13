# -*- coding: utf-8 -*-
"""日志持久化、设置读写、抖音浏览器会话管理。

- 打印日志按天存 CSV：logs/print_YYYY-MM-DD.csv
- 设置读写：settings.json
- 抖音会话：启动/退出时清理本地浏览器登录会话（每次运行都需重新扫码）
"""
import csv
import json
import random
import shutil
from datetime import datetime
from pathlib import Path

from .config import (
    APP_DIR, DOUYIN_BROWSER_PROFILE_ROOT, LOG_DIR, LOG_FIELDS, SETTINGS_PATH,
)

# 本次运行共享的浏览器会话目录（None 表示尚未创建）。
_RUN_PROFILE_DIR = None


def purge_douyin_profiles() -> None:
    """清空本机缓存的抖音浏览器会话目录（含扫码登录后的 cookie 等凭证）。

    启动与退出时各调用一次：退出负责正常清理，启动负责兜底清理上次
    强制关闭时可能残留的会话，确保每次运行都必须重新扫码。
    """
    root = DOUYIN_BROWSER_PROFILE_ROOT
    if not root.is_dir():
        return
    for item in root.iterdir():
        try:
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
        except OSError:
            pass


def run_profile_dir() -> Path:
    """本次运行共享的浏览器会话目录：首次使用时创建，之后校验/采集复用。

    运行内只扫一次码；程序退出（或下次启动兜底）时由 purge 清掉，
    保证每次重新启动都必须重新扫码登录。
    """
    global _RUN_PROFILE_DIR
    if _RUN_PROFILE_DIR is None:
        _RUN_PROFILE_DIR = DOUYIN_BROWSER_PROFILE_ROOT / (
            f"session-{datetime.now():%Y%m%d-%H%M%S}-{random.randint(1000, 9999)}"
        )
        _RUN_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    return _RUN_PROFILE_DIR


# ── 打印日志 CSV ─────────────────────────────────────────────
def today_log_path() -> Path:
    return LOG_DIR / f"print_{datetime.now():%Y-%m-%d}.csv"


def append_log(row: list):
    try:
        LOG_DIR.mkdir(exist_ok=True)
        path = today_log_path()
        new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            if new:
                w.writerow(LOG_FIELDS)
            w.writerow(row)
    except OSError:
        pass


def read_today_rows() -> list:
    path = today_log_path()
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    return rows[1:]


# ── 设置读写 ────────────────────────────────────────────────
def load_settings() -> dict:
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_settings(data: dict):
    try:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError:
        pass
