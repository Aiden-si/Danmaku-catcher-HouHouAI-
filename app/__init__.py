# -*- coding: utf-8 -*-
"""噜噜助手：抖音直播间弹幕与标签打印系统。

包结构：
    app/config.py       全局配置（路径 / 常量 / 默认值）
    app/theme.py        主题与 QSS 样式
    app/widgets.py      自绘小组件（状态灯 / 二维码 / 小票预览 / 日志行）
    app/danmu.py        弹幕数据源（可替换）与过滤引擎
    app/label.py        标签位图渲染
    app/print.py        打印引擎（队列 + GDI 静默输出）
    app/log.py          日志持久化 / 设置读写 / 抖音会话清理
    app/main_window.py  主窗口（UI + 业务编排）
    main.py             程序入口
"""

__version__ = "2.0.0"
