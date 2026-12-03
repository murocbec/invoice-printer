# -*- coding: utf-8 -*-
"""
排版核心：把一组图片按「A4 一页两张」规则排好。

纯逻辑，不依赖 GUI，方便单独测试。

设计要点（v2 修正）：
    所有尺寸计算都在【毫米空间】完成，渲染时才按 dpi 换算成像素。
    v1 直接比较「原图像素」和「格子像素」，而格子像素数随渲染 dpi 变化，
    导致同一张图在 110dpi 预览时被缩小填满、在 300dpi 打印时却按原像素贴图，
    只有格子宽度的一半 —— 即「预览正常、打印变小」的 bug。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageOps

MM_PER_INCH = 25.4
A4_MM = (210.0, 297.0)

# 缩放模式
FIT_FILL = "fill"      # 等比缩放填满半页（可能放大，模糊程度取决于原图分辨率）
FIT_NATIVE = "native"  # 按图片自身物理尺寸打印，绝不放大（小图会很小，但绝对清晰）


def mm_to_px(mm: float, dpi: int) -> int:
    return int(round(mm / MM_PER_INCH * dpi))


@dataclass
class Layout:
    """版面参数。单位统一用毫米，渲染时按 dpi 换算。"""

    margin_mm: float = 12.0        # 四周页边距
    gutter_mm: float = 6.0         # 两张发票之间的间距
    per_page: int = 2              # 每页几张：1 或 2
    dpi: int = 300                 # 渲染精度
    fit_mode: str = FIT_FILL       # fill / native
    cut_line: bool = False         # 是否在间距中间画裁切线
    assume_dpi: float = 300.0      # 图片没有自带 dpi 标记时，按多少 dpi 推算其物理尺寸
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


def source_dpi(img: Image.Image, fallback: float = 300.0) -> float:
    """读图片自带的 DPI 标记；没有就按 fallback 算物理尺寸。"""
    info = getattr(img, "info", {}) or {}
    d = info.get("dpi")
    try:
        if isinstance(d, (tuple, list)) and d:
            v = float(d[0])
            if v > 1:
                return v
    except Exception:
        pass
    return fallback


# --------------------------------------------------------------------------- #
# 版面几何（毫米空间，与渲染 dpi 无关）
# --------------------------------------------------------------------------- #

def slot_boxes_mm(layout: Layout) -> List[Tuple[float, float, float, float]]:
    """每个格子的 (left, top, width, height)，单位毫米。"""
    page_w, page_h = layout.page_mm
    n = layout.slots
    avail_w = page_w - 2 * layout.margin_mm
    avail_h = page_h - 2 * layout.margin_mm - (n - 1) * layout.gutter_mm
    if avail_w <= 1 or avail_h <= 1:
        raise ValueError("页边距/间距太大，可用区域已为 0，请调小。")

    slot_h = avail_h / n
    if slot_h <= 1:
        raise ValueError("每页张数太多或页边距太大，格子高度不足。")

    boxes = []
    for i in range(n):
        top = layout.margin_mm + i * (slot_h + layout.gutter_mm)
        boxes.append((layout.margin_mm, top, avail_w, slot_h))
    return boxes


def slot_boxes(layout: Layout) -> List[Tuple[int, int, int, int]]:
    """每个格子的 (left, top, width, height)，单位像素。"""
    out = []
    for x, y, w, h in slot_boxes_mm(layout):
        out.append((mm_to_px(x, layout.dpi), mm_to_px(y, layout.dpi),
                    mm_to_px(w, layout.dpi), mm_to_px(h, layout.dpi)))
    return out


def plan_size_mm(
    img: Image.Image,
    slot_w_mm: float,
    slot_h_mm: float,
    fit_mode: str = FIT_FILL,
    assume_dpi: float = 300.0,
) -> Tuple[float, float]:
    """
    决定这张图落到纸上占多大（毫米）。返回 (宽mm, 高mm)。

    fill   : 等比缩放到刚好填满格子的一边，另一边留白。与渲染 dpi 完全无关。
    native : 按图片自身物理尺寸（像素 ÷ 自带 dpi，缺省 assume_dpi）打印；
             没超过格子就原样，超了才等比缩小。也不受渲染 dpi 影响。
    """
    if img.width <= 0 or img.height <= 0:
        return 0.0, 0.0

    aspect = img.width / img.height

    if fit_mode == FIT_NATIVE:
        dpi = source_dpi(img, assume_dpi)
        w0 = img.width / dpi * MM_PER_INCH
        h0 = img.height / dpi * MM_PER_INCH
        scale = min(1.0, slot_w_mm / w0 if w0 else 1.0, slot_h_mm / h0 if h0 else 1.0)
        return w0 * scale, h0 * scale

    # fill
    slot_aspect = slot_w_mm / slot_h_mm if slot_h_mm else 1.0
    if aspect >= slot_aspect:
        w = slot_w_mm
        h = slot_w_mm / aspect
    else:
        h = slot_h_mm
        w = slot_h_mm * aspect
    return w, h


def printed_width_mm(img: Image.Image, layout: Layout) -> float:
    """这张图实际会打印多宽（毫米），用于界面显示。"""
    boxes = slot_boxes_mm(layout)
    _, _, sw, sh = boxes[0]
    w, _ = plan_size_mm(img, sw, sh, layout.fit_mode, layout.assume_dpi)
    return w


def effective_dpi(img: Image.Image, layout: Layout) -> float:
    """这张图落到纸上的有效清晰度。"""
    w_mm = printed_width_mm(img, layout)
    if w_mm <= 0:
        return 0.0
    return img.width / (w_mm / MM_PER_INCH)


def effective_dpis(images: Sequence[Image.Image], layout: Layout) -> List[float]:
    return [effective_dpi(img, layout) for img in images]


# --------------------------------------------------------------------------- #
# 渲染
# --------------------------------------------------------------------------- #

def _render_image(img: Image.Image, w_mm: float, h_mm: float, dpi: int) -> Image.Image:
    """按目标毫米尺寸，在指定 dpi 下算出像素尺寸并重采样。"""
    nw = max(1, mm_to_px(w_mm, dpi))
    nh = max(1, int(round(nw * img.height / img.width)))
    if (nw, nh) == img.size:
        return img
    upscaling = nw > img.width
    resample = Image.BICUBIC if upscaling else Image.LANCZOS
    return img.resize((nw, nh), resample)


def compose(images: Sequence[Image.Image], layout: Layout) -> List[Image.Image]:
    """把图片分组排成若干张 A4 页面图像。"""
    if not images:
        return []

    page_w, page_h = layout.page_mm
    W = mm_to_px(page_w, layout.dpi)
    H = mm_to_px(page_h, layout.dpi)
    boxes_mm = slot_boxes_mm(layout)
    boxes_px = slot_boxes(layout)
    n = layout.slots

    pages: List[Image.Image] = []
    for start in range(0, len(images), n):
        chunk = images[start:start + n]
        page = Image.new("RGB", (W, H), "white")
        for img, (x_mm, y_mm, sw_mm, sh_mm), (bx, by, bw, bh) in zip(
            chunk, boxes_mm, boxes_px
        ):
            w_mm, h_mm = plan_size_mm(img, sw_mm, sh_mm, layout.fit_mode, layout.assume_dpi)
            if w_mm <= 0 or h_mm <= 0:
                continue
            drawn = _render_image(img, w_mm, h_mm, layout.dpi)
            x = bx + (bw - drawn.width) // 2
            y = by + (bh - drawn.height) // 2
            page.paste(drawn, (x, y))

        if layout.cut_line and n > 1:
            _draw_cut_lines(page, layout, boxes_px)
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


def save_pdf(pages: Sequence[Image.Image], path: str, dpi: int = 300) -> str:
    if not pages:
        raise ValueError("没有可输出的页面。")
    first, rest = pages[0], list(pages[1:])
    first.save(path, "PDF", save_all=True, append_images=rest, resolution=dpi)
    return path


def preview_page(images: Sequence[Image.Image], layout: Layout, dpi: int = 96) -> Image.Image:
    """给界面用的低精度预览（几何与打印完全一致，只是分辨率低）。"""
    small = Layout(
        margin_mm=layout.margin_mm,
        gutter_mm=layout.gutter_mm,
        per_page=layout.per_page,
        dpi=dpi,
        fit_mode=layout.fit_mode,
        cut_line=layout.cut_line,
        assume_dpi=layout.assume_dpi,
        page_mm=layout.page_mm,
    )
    pages = compose(images, small)
    if pages:
        return pages[0]
    return Image.new("RGB", (mm_to_px(210, dpi), mm_to_px(297, dpi)), "white")
