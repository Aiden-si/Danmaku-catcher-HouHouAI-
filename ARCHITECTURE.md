# 噜噜助手 · 架构与使用说明

> 抖音直播间弹幕捕获 + 热敏标签打印系统（PyQt6）

本文档面向后续接手维护的开发者，讲清楚三件事：

1. **代码在哪、每个文件干什么**（架构）
2. **一条弹幕从进来到打印出去，数据怎么流转**（核心链路）
3. **想加功能 / 改功能，该动哪个文件**（增删改指南）

---

## 目录

- [1. 项目结构](#1-项目结构)
- [2. 模块职责一览](#2-模块职责一览)
- [3. 核心数据流](#3-核心数据流)
- [4. 关键设计约定](#4-关键设计约定)
- [5. 运行与打包](#5-运行与打包)
- [6. 常见功能增删改指南](#6-常见功能增删改指南)
- [7. 测试方法](#7-测试方法)

---

## 1. 项目结构

重构后的代码从「1650 行单文件」拆成了「一个 `app/` 包 + 一个入口」，每个文件职责单一：

```
HouHouAI/
├── main.py                  # 程序入口：只负责启动，不含业务逻辑
├── app/                     # 业务代码包
│   ├── __init__.py          # 包说明 + 版本号
│   ├── config.py            # 全局配置：路径 / 常量 / 默认值（纯配置，无依赖）
│   ├── theme.py             # 主题颜色 + QSS 样式表
│   ├── widgets.py           # 自绘小组件：状态灯 / 二维码 / 小票预览 / 日志行
│   ├── danmu.py             # 弹幕数据源（可替换）+ 过滤引擎 + 直播间解析
│   ├── label.py             # 标签位图渲染（Pillow）
│   ├── print.py             # 打印引擎（队列 + Windows GDI 静默输出）
│   ├── log.py               # 日志 CSV 持久化 / 设置读写 / 抖音会话清理
│   └── main_window.py       # 主窗口：UI 构建 + 业务编排
├── assets/                  # 图标资源（ico / icns / png）
├── vendor/                  # 第三方采集组件（DouyinLiveWebFetcher，不改动）
├── data/                    # 运行期临时数据（抖音浏览器会话，会被清理）
├── logs/                    # 打印日志（按天生成 CSV）
├── settings.json            # 用户设置（纸张尺寸 / 标签排版 / 商家名）
└── requirements.txt         # 依赖清单
```

### 依赖关系（谁 import 谁）

```
main.py ──→ app.main_window ──→ app.config / theme / widgets / danmu / label / print / log
                                   │
                                   └── widgets ──→ label（预览复用同一张位图）
                                        print  ──→ label（打印复用同一张位图）
                                        danmu  ──→ log（复用浏览器会话目录）
```

**依赖方向是单向、向下的**：`config` 和 `label` 是最底层，不依赖任何业务模块；`main_window` 是最上层，负责把大家串起来。这样不会出现循环 import，改底层不影响上层。

---

## 2. 模块职责一览

### `app/config.py` —— 全局配置
放「路径定位、常量、默认值」。**纯配置，不 import PyQt / Pillow**，任何模块都能安全引用。

- `APP_DIR`：资源根目录（自动识别普通运行 vs PyInstaller 打包）
- `LOG_DIR` / `SETTINGS_PATH`：日志、设置文件路径
- `LABEL_WIDTH_MM` / `LABEL_HEIGHT_MM` / `LABEL_DPI`：标签默认尺寸与分辨率
- `DEFAULT_LABEL_LAYOUT`：标签上 4 个字段（商家/昵称/弹幕/时间）的默认排版
- `FIELD_LABELS`：字段名 → 界面显示名
- `LOG_FIELDS`：日志 CSV 表头
- `MAX_ROWS`：弹幕列表最多保留行数

> **加常量、改默认值、改路径，都来这个文件。**

### `app/theme.py` —— 主题与样式
- `THEMES`：`dark` / `light` 两套配色字典
- `QSS_TEMPLATE`：样式模板，用 `@KEY` 占位
- `build_qss(theme)`：把占位符替换成实际颜色

> **改配色、加样式，来这个文件。** 不用碰界面代码。

### `app/widgets.py` —— 自绘小组件
只关心「画什么、怎么响应鼠标」，不关心业务数据从哪来。

- `StatusDot`：状态指示灯（灰/绿/红）
- `QRWidget`：二维码（有 qrcode 库画真码，没有就画示意图）
- `ReceiptPreview`：小票预览，可点击选中字段、拖拽调整位置
- `LogRow`：弹幕列表里的一行卡片

> **加 UI 小组件，优先放这里。**

### `app/danmu.py` —— 数据源 + 过滤
- `DanmuSource`（基类）：所有数据源都继承它，通过 `message` / `status` / `log` 三个信号和界面通信
- `MockSource`：演示用，随机生成弹幕、模拟断线重连
- `DouyinSource`：真实抖音直播间监听（Playwright + WebSocket）
- `ConnectionCheckSource`：只验证直播间能否连上，不抓取不打印
- `parse_room(text)`：从用户输入提取直播间 ID，拒绝手机分享口令
- `DanmuFilter`：抓取规则过滤（全部/数字/汉字/字母/关键词）

> **换数据源、加新平台（快手/B站）、改过滤规则，来这个文件。**

### `app/label.py` —— 标签渲染
把一份「作业」（job dict）渲染成 Pillow 位图。预览和打印共用 `make_label_image()`，保证**所见即所打**。

- `make_label_image(job, return_boxes)`：渲染标签，可选返回各字段的像素区域
- `merged_layout(layout)`：补齐旧设置缺失的字段（向后兼容）
- `_fit_lines`：按像素宽度自动换行 + 省略号

> **改标签排版、字体、换行逻辑，来这个文件。**

### `app/print.py` —— 打印引擎
- `print_label_job(job)`：把标签位图静默打印到指定打印机（GDI，不生成 PDF）
- `PrintWorker`：后台串行打印队列（QThread），避免卡 UI / 乱序

> **换打印协议（ESC/POS、别的标签机），只改 `print_label_job`。**

### `app/log.py` —— 持久化
- `append_log` / `read_today_rows`：打印日志按天写 CSV（`logs/print_YYYY-MM-DD.csv`）
- `load_settings` / `save_settings`：读写 `settings.json`
- `purge_douyin_profiles` / `run_profile_dir`：抖音浏览器会话的清理与复用

### `app/main_window.py` —— 主窗口
**唯一的「粘合层」**：构建 UI、连接信号、编排数据流。纯逻辑都下沉到上面各模块，这里只留 UI 和信号连接。

---

## 3. 核心数据流

一条弹幕从进来到打印出去的完整路径：

```
抖音/演示数据源 (danmu.py)
   │  message 信号: {user_id, nickname, content, ts}
   ▼
DanmuFilter.check()   ── 不命中 → 丢弃，只更新「收到」计数
   │  命中
   ▼
MainWindow.on_message()  ── 编号 seq+1，组装 rec，插入列表
   │
   ▼
widgets.LogRow 展示   ── 用户勾选
   │
   ▼
MainWindow.make_job(rec)  ── 组装「打印作业」（含纸张/排版/打印机/是否模拟）
   │
   ├── preview 路径：ReceiptPreview.set_job → label.make_label_image 渲染预览
   │
   └── 打印路径：PrintWorker.submit(job) → print_label_job → GDI 静默出票
                                                    │
                                                    ▼
                              on_print_done 回调 → 更新行状态 → log.append_log 写 CSV
```

**关键点**：预览和打印用同一份 `make_label_image` 渲染，所以用户在预览里看到什么、拖到什么位置，打印出来就是什么。

---

## 4. 关键设计约定

1. **单向下依赖**：`config`/`label` 是底层，`main_window` 是顶层，不会循环 import。
2. **数据源可替换**：所有数据源继承 `DanmuSource`，只用三个信号对外通信，界面完全不感知具体实现。
3. **预览 = 打印**：共用 `label.make_label_image`，所见即所打。
4. **旧配置向后兼容**：`merged_layout` 会补齐缺失字段，升级不会弄坏已有 `settings.json`。
5. **可选依赖容错**：`qrcode`、`pywin32`、`Pillow` 等都用 `try/except` 导入，缺了也能启动（只是对应功能降级或提示）。
6. **多平台**：Windows 用 pywin32 静默打印；`_resolve_app_dir` 同时兼容 PyInstaller 单文件（Windows）和 macOS `.app` 打包。

---

## 5. 运行与打包

### 依赖安装

```bash
pip install -r requirements.txt
# 真实抖音连接还需要安装浏览器内核
python -m playwright install chromium
```

### 运行

```bash
python main.py
```

> 说明：本项目开发机用的 Python 是 `D:\Python\python3.12.9\python.exe`（已装好全部依赖）。
> 若用系统默认 Python 报 `No module named 'PyQt6'`，请先 `pip install -r requirements.txt` 或用上面的解释器。

### 打包

- **Windows**：原有 `output_file/HouHouAI.exe` 用 PyInstaller 打包，入口仍是 `main.py`（单文件 + assets/vendor 同级目录），打包命令不变。
- **macOS**：见 `mac_build/build_mac.sh` 与 `苹果电脑打包说明.md`，入口同样是 `main.py`。

---

## 6. 常见功能增删改指南

### 6.1 加一个新的数据源（例如 B 站）

1. 在 `app/danmu.py` 里新增一个类，继承 `DanmuSource`，实现 `run()`；
2. `run()` 里用 `self.message.emit({...})` 发弹幕、`self.status.emit(...)` 报状态、`self.log.emit(...)` 提示；
3. 在 `app/main_window.py` 的 `start_capture()` 里加一个分支，按需实例化你的新源。

**界面和过滤、打印完全不用动**——这就是「数据源可替换」带来的好处。

### 6.2 加一个新的抓取规则（例如「表情」）

在 `app/danmu.py` 的 `DanmuFilter.check()` 里加一个 `if rule == "表情" and ...` 分支即可。

### 6.3 改标签排版 / 字体

- 改默认排版 → `app/config.py` 的 `DEFAULT_LABEL_LAYOUT`
- 改渲染逻辑（换行、字号换算）→ `app/label.py` 的 `make_label_image` / `_fit_lines`
- 界面上的「字号/加粗/字体/对齐/行距/拖拽」控件 → `app/main_window.py` 的 `_build_preview_card`

### 6.4 换打印方式（ESC/POS 或别的标签机）

只改 `app/print.py` 的 `print_label_job()`。它输入一个 job dict、返回 `(是否成功, 提示语)`，队列和 UI 都不受影响。

### 6.5 改配色 / 加主题

改 `app/theme.py` 的 `THEMES` 或 `QSS_TEMPLATE`。想加第三套主题，在 `THEMES` 里加一个 key，并在 `main_window.apply_theme()` 里引用即可。

### 6.6 加一个 UI 小组件

写进 `app/widgets.py`，然后在 `app/main_window.py` 对应布局里 `addWidget`。

### 6.7 加一个新配置项 / 新路径 / 新常量

写进 `app/config.py`。

---

## 7. 测试方法

核心逻辑（过滤、直播间解析、标签渲染、打印 dry_run）都是纯函数，可直接用命令行测：

```bash
# 用已装好依赖的解释器
D:/Python/python3.12.9/python.exe -c "..."   # 或写个临时脚本
```

GUI 冒烟测试用 Qt 的 offscreen 平台，无需真实屏幕：

```python
import os
os.environ['QT_QPA_PLATFORM'] = 'offscreen'   # 无头模式
from PyQt6.QtWidgets import QApplication
from app.main_window import MainWindow
# ... 构造窗口，用 QEventLoop 驱动事件循环来等信号
```

> **注意**：等待 Qt 信号时要用 `QEventLoop`（`QTimer.singleShot` + `loop.exec()`）驱动事件循环，
> 不要用 `time.sleep()`——它会阻塞 Qt 事件循环，导致信号队列不被派发。

本次重构已通过的验证项：

| 验证项 | 结果 |
| --- | --- |
| 全部模块语法编译 | ✅ |
| 主题构建（占位符替换） | ✅ |
| 过滤引擎（全部/数字/汉字/字母/关键词） | ✅ |
| 直播间 ID 解析（链接/纯数字/微信全文/口令拒绝） | ✅ |
| 标签渲染（含超长内容换行省略、字段区域返回） | ✅ |
| 旧 settings.json 兼容加载 | ✅ |
| GUI 窗口构建 + 主题切换 + 过滤联动 | ✅ |
| 弹幕捕获 → 列表展示 | ✅ |
| 勾选 → 预览更新 → 模拟打印 | ✅ |
| 停止捕获 / 日志 CSV 写入 | ✅ |
| 打印 dry_run 与真实失败路径 | ✅ |
