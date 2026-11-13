# -*- coding: utf-8 -*-
"""标签位图渲染：把一份作业（job dict）渲染成 Pillow 图像。

预览（ReceiptPreview）和打印引擎（print.py）共用 make_label_image 这一张位图，
保证"所见即所打"。

改标签排版、字体、换行规则都在这里改。
"""
from pathlib import Path

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = ImageDraw = ImageFont = None

from .config import DEFAULT_LABEL_LAYOUT, LABEL_DPI, LABEL_WIDTH_MM, LABEL_HEIGHT_MM


def _label_font(size: int, bold: bool = False, family: str = "微软雅黑"):
    """使用 Windows 自带中文字体；找不到时由 Pillow 使用默认字体。"""
    if ImageFont is None:
        raise RuntimeError("缺少 Pillow，无法渲染标签")
    font_files = {
        "微软雅黑": ("msyhbd.ttc", "msyh.ttc"),
        "黑体": ("simhei.ttf", "simhei.ttf"),
        "宋体": ("simsun.ttc", "simsun.ttc"),
        "楷体": ("simkai.ttf", "simkai.ttf"),
    }
    selected = font_files.get(family, font_files["微软雅黑"])
    candidates = [Path("C:/Windows/Fonts") / (selected[0] if bold else selected[1]),
                  Path("C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc"),
                  Path("C:/Windows/Fonts/simhei.ttf")]
    for path in candidates:
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def _fit_lines(draw, text: str, font, max_width: int, max_lines: int) -> list[str]:
    """按像素宽度换行；最后一行加省略号，保证内容永不越过标签边界。"""
    text = str(text or "")
    lines, current = [], ""
    for char in text:
        candidate = current + char
        if current and draw.textlength(candidate, font=font) > max_width:
            lines.append(current)
            current = char
        else:
            current = candidate
    if current or not lines:
        lines.append(current)
    if len(lines) <= max_lines:
        return lines
    last = lines[max_lines - 1]
    while last and draw.textlength(last + "…", font=font) > max_width:
        last = last[:-1]
    return lines[:max_lines - 1] + [last + "…"]


def merged_layout(layout: dict | None) -> dict:
    """补齐旧设置，避免升级后已有 settings.json 无法使用。"""
    layout = layout if isinstance(layout, dict) else {}
    return {
        key: {**defaults, **(layout.get(key) if isinstance(layout.get(key), dict) else {})}
        for key, defaults in DEFAULT_LABEL_LAYOUT.items()
    }


def make_label_image(job: dict, return_boxes=False):
    """将标签按作业尺寸渲染；预览和 GDI 打印共用这一张位图。

    返回 (image, boxes) 当 return_boxes=True，否则只返回 image。
    boxes 记录每个字段渲染后的像素区域，供预览拖拽使用。
    """
    if Image is None:
        raise RuntimeError("缺少 Pillow：请执行 pip install pillow")
    paper_width = max(10.0, float(job.get("paper_width_mm", LABEL_WIDTH_MM)))
    paper_height = max(10.0, float(job.get("paper_height_mm", LABEL_HEIGHT_MM)))
    width = round(paper_width / 25.4 * LABEL_DPI)
    height = round(paper_height / 25.4 * LABEL_DPI)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    px_per_mm = LABEL_DPI / 25.4
    vertical_padding_mm = max(1.0, float(job.get("vertical_padding_mm", 2.0)))
    margin = max(8, round(vertical_padding_mm * px_per_mm))
    safe_bottom = height - margin  # 故意不使用纸张最后部分，避免触发下一张标签。
    layout = merged_layout(job.get("layout"))
    texts = {
        "merchant": str(job.get("merchant", "")),
        "nickname": f"昵称：{job.get('nickname', '')}",
        "content": f"弹幕：{job.get('content', '')}",
        "time": f"打印时间：{job.get('time', '')}",
    }
    prepared = {}
    for key in ("merchant", "nickname", "content", "time"):
        spec = layout[key]
        x = max(margin, min(width - margin - 1, round(float(spec["x"]) * px_per_mm)))
        y = max(margin, min(safe_bottom - 1, round(float(spec["y"]) * px_per_mm)))
        # Pillow 字号为像素；界面使用更易理解的 pt，按 300dpi 换算。
        font = _label_font(max(8, round(float(spec["size"]) * LABEL_DPI / 72)), bool(spec["bold"]),
                           str(spec.get("font", "微软雅黑")))
        max_width = max(1, width - margin - x)
        ascent_box = draw.textbbox((0, 0), "测", font=font)
        line_height = max(1, ascent_box[3] - ascent_box[1] + round(float(spec.get("line_spacing", 0.4)) * px_per_mm))
        prepared[key] = {"spec": spec, "x": x, "y": y, "font": font, "max_width": max_width,
                         "line_height": line_height}

    # 以字段的 Y 坐标为界：上一字段不会压到下一字段，也永远不会越过底部安全区。
    ordered = sorted(prepared, key=lambda key: prepared[key]["y"])
    boxes = {}
    for index, key in enumerate(ordered):
        item = prepared[key]
        next_y = prepared[ordered[index + 1]]["y"] - round(px_per_mm * 0.5) if index + 1 < len(ordered) else safe_bottom
        allowed_bottom = max(item["y"] + item["line_height"], next_y)
        y = min(item["y"], allowed_bottom - item["line_height"])
        max_lines = max(1, (allowed_bottom - y) // item["line_height"])
        lines = _fit_lines(draw, texts[key], item["font"], item["max_width"], max_lines)
        align = str(item["spec"].get("align", "auto"))
        if align == "auto":
            align = "center" if key == "merchant" else "left"
        used_height = 0
        for line in lines:
            line_width = int(draw.textlength(line, font=item["font"]))
            draw_x = item["x"] if align == "left" else (
                item["x"] + max(0, (item["max_width"] - line_width) // 2) if align == "center"
                else item["x"] + max(0, item["max_width"] - line_width))
            draw.text((draw_x, y + used_height), line, fill="black", font=item["font"])
            used_height += item["line_height"]
        # 存储渲染后的点击区，含最小高度，便于预览拖动。
        boxes[key] = (item["x"], y, max(20, item["max_width"] if not lines else min(item["max_width"], max(
            int(draw.textlength(line, font=item["font"])) for line in lines))), max(item["line_height"], used_height))
    return (image, boxes) if return_boxes else image
