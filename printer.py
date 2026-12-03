# -*- coding: utf-8 -*-
"""
Windows 打印模块。

用 win32print + Pillow 的 ImageWin 直接把页面位图送到打印机 DC，
不依赖 Adobe / WPS 等外部阅读器，也不产生临时文件。
非 Windows 或缺少 pywin32 时降级为「导出 PDF 后由用户自行打印」。
"""

from __future__ import annotations

import os
import sys
from typing import List, Sequence

IS_WINDOWS = sys.platform.startswith("win")

try:
    if IS_WINDOWS:
        import win32con
        import win32print
        import win32ui
        from PIL import ImageWin
        HAS_WIN32 = True
    else:
        HAS_WIN32 = False
except Exception:  # pywin32 未安装或版本异常
    HAS_WIN32 = False


def available_printers() -> List[str]:
    """返回本机打印机名称列表；非 Windows 返回空列表。"""
    if not HAS_WIN32:
        return []
    try:
        flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
        items = win32print.EnumPrinters(flags, None, 2)
        return [it["pPrinterName"] for it in items]
    except Exception:
        return []


def default_printer() -> str:
    if not HAS_WIN32:
        return ""
    try:
        return win32print.GetDefaultPrinter()
    except Exception:
        return ""


def print_pages(
    pages: Sequence,
    printer_name: str = "",
    job_name: str = "发票打印",
) -> None:
    """
    把若干页 RGB 位图逐页送打印。
    每页按可打印区域等比缩放并居中，所以即使打印机默认纸张不是 A4 也不会被裁切。
    """
    if not HAS_WIN32:
        raise RuntimeError("当前系统不支持直接打印，请改用「导出 PDF」。")
    if not pages:
        raise ValueError("没有可打印的页面。")

    name = printer_name or default_printer()
    if not name:
        raise RuntimeError("没有找到可用的打印机。")

    hdc = win32ui.CreateDC()
    hdc.CreatePrinterDC(name)

    try:
        printable_w = hdc.GetDeviceCaps(win32con.HORZRES)
        printable_h = hdc.GetDeviceCaps(win32con.VERTRES)

        hdc.StartDoc(job_name)
        try:
            for page in pages:
                hdc.StartPage()
                scale = min(printable_w / page.width, printable_h / page.height)
                w = max(1, int(page.width * scale))
                h = max(1, int(page.height * scale))
                x = (printable_w - w) // 2
                y = (printable_h - h) // 2
                dib = ImageWin.Dib(page)
                dib.draw(hdc.GetHandleOutput(), (x, y, x + w, y + h))
                hdc.EndPage()
        finally:
            hdc.EndDoc()
    finally:
        try:
            hdc.DeleteDC()
        except Exception:
            pass


def open_with_default_app(path: str) -> None:
    """导出 PDF 后用系统默认程序打开，方便用户自己 Ctrl+P。"""
    if IS_WINDOWS:
        os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        os.system(f'open "{path}"')
    else:
        os.system(f'xdg-open "{path}"')
