# -*- coding: utf-8 -*-
"""
排版核心：把一组图片按「A4 一页两张」规则排好。

纯逻辑，不依赖 GUI，方便单独测试。
默认行为：图片等比缩放以适配半页，但【绝不放大】——
发票被放大打印才会模糊，所以默认最大缩放比就是 1.0。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageOps

MM_PER_INCH = 25.4
A4_MM = (210.0, 297.0)


def mm_to_px(mm: float, dpi: int) -> int:
    return int(round(mm / MM_PER_INCH * dpi))


@dataclass
class Layout:
    """版面参数。单位统一用毫米，渲染时按 dpi 换算。"""

    margin_mm: float = 12.0        # 四周页边距
    gutter_mm: float = 6.0         # 两张发票之间的间距
    per_page: int = 2              # 每页几张：1 或 2
    dpi: int = 300                 # 渲染精度
    allow_upscale: bool = False    # 是否允许把小图放大到填满格子（会更模糊）
    cut_line: bool = False         # 是否在间距中间画裁切线
    page_mm: Tuple[float, float] = A4_MM

    @property
    def slots(self) -> int:
        return 1 if self.per_page < 1 else int(self.per_page)


# --------------------------------------------------------------------------- #
# 图片预处理
# --------------------------------------------------------------------------- #

def normalize(img: Image.Image) -> Image.Image:
    """统一成 RGB 白底，处理透明 PNG、调色板图、CMYK 扫描件。"""
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        bg = Image.new("RGB", img.size, "white")
        bg.paste(img, mask=img.split()[-1])
        return bg
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def load_image(path: str) -> Image.Image:
    """读图并校正手机拍照的 EXIF 旋转。"""
    with Image.open(path) as raw:
        raw.load()
        img = ImageOps.exif_transpose(raw)
        return normalize(img)


# --------------------------------------------------------------------------- #
# 版面几何
# --------------------------------------------------------------------------- #

def slot_boxes(layout: Layout) -> List[Tuple[int, int, int, int]]:
    """返回每个格子可用的 (left, top, width, height)，单位像素。"""
    page_w, page_h = layout.page_mm
    w = mm_to_px(page_w, layout.dpi)
    h = mm_to_px(page_h, layout.dpi)
    m = mm_to_px(layout.margin_mm, layout.dpi)
    g = mm_to_px(layout.gutter_mm, layout.dpi)
    n = layout.slots

    avail_w = w - 2 * m
    avail_h = h - 2 * m - (n - 1) * g
    if avail_w <= 0 or avail_h <= 0:
        raise ValueError("页边距/间距太大，可用区域已为 0，请调小。")

    slot_h = avail_h // n
    if slot_h <= 0:
        raise ValueError("每页张数太多或页边距太大，格子高度不足。")

    boxes = []
    for i in range(n):
        top = m + i * (slot_h + g)
        boxes.append((m, top, avail_w, slot_h))
    return boxes


def _fit(img: Image.Image, box_w: int, box_h: int, allow_upscale: bool):
    """等比缩放到框内，返回 (新图, 缩放比)。"""
    scale = min(box_w / img.width, box_h / img.height)
    if not allow_upscale:
        scale = min(scale, 1.0)
    nw = max(1, int(round(img.width * scale)))
    nh = max(1, int(round(img.height * scale)))
    if (nw, nh) == img.size:
        return img, scale
    resample = Image.LANCZOS if scale < 1 else Image.BICUBIC
    return img.resize((nw, nh), resample), scale


# --------------------------------------------------------------------------- #
# 渲染
# --------------------------------------------------------------------------- #

def compose(images: Sequence[Image.Image], layout: Layout) -> List[Image.Image]:
    """把图片分组排成若干张 A4 页面图像。"""
    if not images:
        return []

    page_w, page_h = layout.page_mm
    W = mm_to_px(page_w, layout.dpi)
    H = mm_to_px(page_h, layout.dpi)
    boxes = slot_boxes(layout)
    n = layout.slots

    pages: List[Image.Image] = []
    for start in range(0, len(images), n):
        chunk = images[start:start + n]
        page = Image.new("RGB", (W, H), "white")
        for img, (bx, by, bw, bh) in zip(chunk, boxes):
            fitted, _ = _fit(img, bw, bh, layout.allow_upscale)
            x = bx + (bw - fitted.width) // 2
            y = by + (bh - fitted.height) // 2
            page.paste(fitted, (x, y))

        if layout.cut_line and n > 1:
            _draw_cut_lines(page, layout, boxes)
        pages.append(page)
    return pages


def _draw_cut_lines(page: Image.Image, layout: Layout, boxes):
    """在格子间距正中画浅灰虚线，方便裁纸。"""
    m = mm_to_px(layout.margin_mm, layout.dpi)
    g = mm_to_px(layout.gutter_mm, layout.dpi)
    draw = ImageDraw.Draw(page)
    x0 = m
    x1 = page.width - m
    for i in range(len(boxes) - 1):
        _, by, _, bh = boxes[i]
        y = by + bh + g // 2
        step = mm_to_px(2, layout.dpi)
        length = mm_to_px(4, layout.dpi)
        x = x0
        while x < x1:
            draw.line([(x, y), (min(x + length, x1), y)], fill=(170, 170, 170), width=1)
            x += step


def effective_dpis(images: Sequence[Image.Image], layout: Layout) -> List[float]:
    """
    每张图实际落到纸上的有效清晰度（dpi）。
    >= 300 很锐利；150~300 可接受；< 150 说明图被放大了，打印会糊。
    """
    boxes = slot_boxes(layout)
    out = []
    for img, (bx, by, bw, bh) in zip(images, boxes * (len(images) // layout.slots + 1)):
        _, scale = _fit(img, bw, bh, layout.allow_upscale)
        out.append(layout.dpi / scale if scale > 0 else 0.0)
    return out


def save_pdf(pages: Sequence[Image.Image], path: str, dpi: int = 300) -> str:
    if not pages:
        raise ValueError("没有可输出的页面。")
    first, rest = pages[0], list(pages[1:])
    first.save(path, "PDF", save_all=True, append_images=rest, resolution=dpi)
    return path


def preview_page(images: Sequence[Image.Image], layout: Layout, dpi: int = 96) -> Image.Image:
    """给界面用的低精度预览。"""
    small = Layout(
        margin_mm=layout.margin_mm,
        gutter_mm=layout.gutter_mm,
        per_page=layout.per_page,
        dpi=dpi,
        allow_upscale=layout.allow_upscale,
        cut_line=layout.cut_line,
        page_mm=layout.page_mm,
    )
    pages = compose(images, small)
    return pages[0] if pages else Image.new("RGB", (mm_to_px(210, dpi), mm_to_px(297, dpi)), "white")
