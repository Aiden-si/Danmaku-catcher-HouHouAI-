# -*- coding: utf-8 -*-
"""全局配置：路径定位、常量、默认值。

这个模块是纯配置，不依赖 PyQt / Pillow，任何模块都能安全导入。
新增功能时，把"全局常量 / 默认值 / 路径"放这里，方便集中查找和修改。
"""
import sys
from datetime import datetime
from pathlib import Path

# ── 路径定位 ──────────────────────────────────────────────────
def _resolve_app_dir() -> Path:
    """定位资源根目录（assets / vendor / settings.json 所在处）。"""
    if getattr(sys, "frozen", False):  # PyInstaller 编译产物
        exe = Path(sys.executable).resolve()
        cands = [exe.parent]  # Windows 单文件：exe 同级目录
        if exe.parent.name == "MacOS" and exe.parent.parent.name == "Contents":
            mac_root = exe.parent.parent.parent  # HouHouAI.app
            cands += [mac_root.parent, mac_root / "Contents" / "Resources"]
        for c in cands:
            if (c / "assets").is_dir():
                return c
        return exe.parent
    return Path(sys.argv[0]).resolve().parent


# 资源根目录：程序包上一级（即项目根目录），assets/vendor/settings.json 都在这。
APP_DIR = _resolve_app_dir()
LOG_DIR = APP_DIR / "logs"
SETTINGS_PATH = APP_DIR / "settings.json"

DOUYIN_FETCHER_DIR = APP_DIR / "vendor" / "DouyinLiveWebFetcher"
DOUYIN_BROWSER_PROFILE_ROOT = APP_DIR / "data" / "douyin-browser-profile"

ICON_PATH = APP_DIR / "assets" / "lulu-monkey.ico"
LOGO_PATH = APP_DIR / "assets" / "lulu-monkey.png"  # 窗口左上角 logo 用的猴子图

# ── 标签默认值 ────────────────────────────────────────────────
# 默认适配 30×40mm 竖向热敏标签；每份作业仍可携带自己的自定义尺寸。
# 标签机使用固定横向 40×30mm；默认保留底部安全区，避免越过切纸线。
LABEL_WIDTH_MM, LABEL_HEIGHT_MM, LABEL_DPI = 40, 30, 300

# 标签上四个字段的默认排版（单位 mm / pt），settings.json 缺失时用它兜底。
DEFAULT_LABEL_LAYOUT = {
    "merchant": {"x": 2.0, "y": 2.0, "size": 9, "bold": True, "font": "微软雅黑", "align": "auto", "line_spacing": 0.5},
    "nickname": {"x": 2.0, "y": 8.0, "size": 7, "bold": False, "font": "微软雅黑", "align": "auto", "line_spacing": 0.3},
    "content": {"x": 2.0, "y": 13.0, "size": 8, "bold": True, "font": "微软雅黑", "align": "auto", "line_spacing": 0.5},
    "time": {"x": 2.0, "y": 24.0, "size": 6, "bold": False, "font": "微软雅黑", "align": "auto", "line_spacing": 0.2},
}

# 界面下拉框里展示给用户的字段名（顺序即显示顺序）。
FIELD_LABELS = {
    "merchant": "商家名称",
    "nickname": "用户昵称",
    "content": "弹幕文本",
    "time": "打印时间",
}

# 打印日志 CSV 表头。
LOG_FIELDS = ["序号", "时间", "用户ID", "昵称", "内容", "打印状态"]

# 弹幕瀑布流最多保留的行数。
MAX_ROWS = 300
