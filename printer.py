# -*- coding: utf-8 -*-
"""
跨平台打印模块。

Windows : win32print + Pillow ImageWin，直接把位图送到打印机 DC，不依赖外部阅读器。
macOS   : 生成临时 PDF 交给 CUPS 的 lp 命令，A4 + 适页，不装任何额外软件。
其他系统 : 只要能调 lp（CUPS）就能打，否则降级为「导出 PDF 自行打印」。
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from typing import List, Sequence

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")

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


# --------------------------------------------------------------------------- #
# 打印机列表
# --------------------------------------------------------------------------- #

def _cups(cmd: List[str], timeout: float = 10.0) -> subprocess.CompletedProcess:
    env = dict(os.environ, LC_ALL="C", LANG="C")  # 尽量拿英文输出，少点本地化解析坑
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)


def _cups_printers() -> List[str]:
    if not (IS_MAC or IS_LINUX):
        return []
    try:
        # -e 只输出目的地名称，一行一个，不受「accepting requests since …」这类本地化文案干扰
        r = _cups(["lpstat", "-e"])
        if r.returncode != 0:
            return []
        names = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
        return names
    except Exception:
        return []


def _cups_default() -> str:
    if not (IS_MAC or IS_LINUX):
        return ""
    try:
        r = _cups(["lpstat", "-d"])
        if r.returncode != 0:
            return ""
        text = (r.stdout or "").strip()
        # 英文是 "system default destination: X"，中文是「系统默认目的位置：X」，半角/全角冒号都要认
        for sep in (":", "："):
            if sep in text:
                return text.split(sep, 1)[1].strip()
        return ""
    except Exception:
        return ""


def available_printers() -> List[str]:
    """返回本机打印机名称列表。"""
    if HAS_WIN32:
        try:
            flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
            items = win32print.EnumPrinters(flags, None, 2)
            return [it["pPrinterName"] for it in items]
        except Exception:
            return []
    return _cups_printers()


def default_printer() -> str:
    if HAS_WIN32:
        try:
            return win32print.GetDefaultPrinter()
        except Exception:
            return ""
    return _cups_default()


# --------------------------------------------------------------------------- #
# 打印
# --------------------------------------------------------------------------- #

def print_pages(
    pages: Sequence,
    printer_name: str = "",
    job_name: str = "发票打印",
    dpi: int = 300,
) -> None:
    """
    打印若干页 RGB 位图。每页等比缩放并居中，纸张固定 A4。
    抽象出的 printer_name 为空时使用系统默认打印机。
    """
    if not pages:
        raise ValueError("没有可打印的页面。")

    name = (printer_name or "").strip()
    if name.startswith("（") or name.startswith("("):  # 界面上的占位文字
        name = ""

    if HAS_WIN32:
        _print_windows(pages, name, job_name)
    elif IS_MAC or IS_LINUX:
        _print_cups(pages, name, job_name, dpi)
    else:
        raise RuntimeError("当前系统不支持直接打印，请改用「导出 PDF」。")


def _print_windows(pages: Sequence, printer_name: str, job_name: str) -> None:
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


def _print_cups(pages: Sequence, printer_name: str, job_name: str, dpi: int) -> None:
    """写临时 PDF，用 lp 交给 CUPS。PDF 本身是 A4，配 fit-to-page 避免被非打印区裁掉。"""
    name = printer_name or default_printer()
    fd, path = tempfile.mkstemp(suffix=".pdf", prefix="invoice_")
    os.close(fd)
    try:
        first, rest = pages[0], list(pages[1:])
        first.save(path, "PDF", save_all=True, append_images=rest, resolution=dpi)

        cmd = ["lp", "-t", job_name, "-o", "media=A4", "-o", "fit-to-page"]
        if name:
            cmd += ["-d", name]
        cmd.append(path)

        try:
            r = _cups(cmd, timeout=120.0)
        except FileNotFoundError as e:
            raise RuntimeError("系统里没有 lp 命令，无法直接打印。") from e

        if r.returncode != 0:
            msg = (r.stderr or r.stdout or "").strip() or f"lp 返回码 {r.returncode}"
            raise RuntimeError(msg)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


# --------------------------------------------------------------------------- #
# 用系统默认程序打开导出物
# --------------------------------------------------------------------------- #

def open_with_default_app(path: str) -> None:
    if IS_WINDOWS:
        os.startfile(path)  # noqa: S606
    elif IS_MAC:
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
