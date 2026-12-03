# -*- coding: utf-8 -*-
"""
跨平台打印模块。

Windows : win32print + Pillow ImageWin，直接把位图送到打印机 DC，不依赖外部阅读器。
macOS   : 生成临时 PDF 交给 CUPS 的 lp 命令，A4 + 适页，不装任何额外软件。
其他系统 : 只要能调 lp（CUPS）就能打，否则降级为「导出 PDF 自行打印」。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import List, Optional, Sequence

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

def _tool(name: str) -> str:
    """
    找系统命令的绝对路径。

    打成 .app 后从访达启动，PATH 只有 /usr/bin:/bin:/usr/sbin:/sbin 这种极简值，
    依赖 PATH 找 lp/lpstat 有风险，这里显式定位。
    """
    for cand in (shutil.which(name), f"/usr/bin/{name}", f"/usr/sbin/{name}"):
        if cand and os.path.exists(cand):
            return cand
    return name


def _cups(cmd: List[str], timeout: float = 10.0) -> subprocess.CompletedProcess:
    if cmd and "/" not in cmd[0]:
        cmd = [_tool(cmd[0])] + cmd[1:]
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
# 队列与状态（用于「点了没反应」这类问题的自检）
#
# 注意：macOS 的 lp/lpstat 走的是 CoreFoundation 本地化，设 LC_ALL=C 也仍然是中文，
# 所以关键字要中英双写。凡是拿不准的地方一律按「结构」判断（任务在不在队列里），
# 不依赖文案。
# --------------------------------------------------------------------------- #

# 「请求id是 NAME-9（1个文件）」/「request id is NAME-9 (1 file(s))」
_JOB_ID_RE = re.compile(r"([^\s()（）]+?-\d+)")


def pending_jobs(printer_name: str = "") -> List[str]:
    """排队中（含正在打印）的任务 id，按队列顺序。"""
    if HAS_WIN32:
        return []
    try:
        cmd = ["lpstat", "-o"] + ([printer_name] if printer_name else [])
        r = _cups(cmd)
        if r.returncode != 0:
            return []
        jobs = []
        for line in r.stdout.splitlines():
            parts = line.split()
            if parts and "-" in parts[0]:
                jobs.append(parts[0])
        return jobs
    except Exception:
        return []


def job_text(job_id: str) -> str:
    """任务的原始状态文字，例如「正在查找打印机。」拿不到时返回空串。"""
    if HAS_WIN32 or not job_id:
        return ""
    try:
        r = _cups(["lpstat", "-l", "-o"])
        if r.returncode != 0:
            return ""
        lines = r.stdout.splitlines()
        for i, line in enumerate(lines):
            if line.split() and line.split()[0] == job_id:
                for sub in lines[i + 1:]:
                    if sub.startswith((" ", "\t")):
                        txt = sub.strip()
                        for head in ("状态：", "状态:", "Status:"):
                            if txt.startswith(head):
                                return txt[len(head):].strip()
                return ""
    except Exception:
        pass
    return ""


def printer_health(printer_name: str = "") -> dict:
    """
    {"exists","accepting","disabled","state","pending"} —— 打印前的体检结果。
    只做只读查询，不会影响队列。
    """
    health = {"exists": False, "accepting": True, "disabled": False,
              "state": "", "pending": 0}
    if HAS_WIN32 or not printer_name:
        health["pending"] = len(pending_jobs(printer_name))
        return health
    health["pending"] = len(pending_jobs(printer_name))
    try:
        r = _cups(["lpstat", "-p", printer_name])
        if r.returncode != 0:
            return health
        health["exists"] = True
        out = r.stdout
        health["disabled"] = ("已停用" in out) or ("disabled" in out.lower())
        # 首行形如「打印机<名称>闲置，启用时间始于…」/「打印机<名称>现在正在打印<名称>-4，…」
        # 次行才是原因，如「正在查找打印机。」
        head = out.splitlines()[0] if out.strip() else ""
        tail = ""
        for line in out.splitlines()[1:]:
            s = line.strip()
            if s:
                tail = s
                break
        body = head
        for prefix in ("打印机", "printer "):
            if body.startswith(prefix):
                body = body[len(prefix):]
                break
        if body.startswith(printer_name):
            body = body[len(printer_name):]
        for sep in ("，启用时间", ", enabled since", "启用时间"):
            if sep in body:
                body = body.split(sep, 1)[0]
        body = body.strip(" ，,")
        health["state"] = " ".join(x for x in (body, tail) if x).strip()
        a = _cups(["lpstat", "-a", printer_name])
        if a.returncode == 0:
            txt = a.stdout
            if "未接受请求" in txt or "not accepting" in txt.lower():
                health["accepting"] = False
    except Exception:
        pass
    return health


def cancel_jobs(printer_name: str = "", only_stuck: bool = False) -> int:
    """取消该打印机队列中的任务，返回取消的条数。only_stuck 时只取消非打印中的。"""
    jobs = pending_jobs(printer_name)
    if not jobs:
        return 0
    if only_stuck:
        jobs = [j for j in jobs if "打印" not in job_text(j) and "printing" not in job_text(j).lower()]
    n = 0
    for j in jobs:
        try:
            if _cups(["cancel", j]).returncode == 0:
                n += 1
        except Exception:
            pass
    return n


# --------------------------------------------------------------------------- #
# 打印
# --------------------------------------------------------------------------- #

def print_pages(
    pages: Sequence,
    printer_name: str = "",
    job_name: str = "发票打印",
    dpi: int = 300,
) -> Optional[str]:
    """
    打印若干页 RGB 位图。每页等比缩放并居中，纸张固定 A4。
    返回任务 id（拿不到时为 None），便于调用方跟踪是否真的打出来了。
    """
    if not pages:
        raise ValueError("没有可打印的页面。")

    name = (printer_name or "").strip()
    if name.startswith("（") or name.startswith("("):  # 界面上的占位文字
        name = ""

    if HAS_WIN32:
        _print_windows(pages, name, job_name)
        return None
    if IS_MAC or IS_LINUX:
        return _print_cups(pages, name, job_name, dpi)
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


def _print_cups(pages: Sequence, printer_name: str, job_name: str, dpi: int) -> Optional[str]:
    """写临时 PDF，用 lp 交给 CUPS。PDF 本身是 A4，配 fit-to-page 避免被非打印区裁掉。

    返回任务 id。注意 lp 返回 0 只代表「任务已入队」，不代表打印机收到，
    是否真的出纸要用 pending_jobs()/job_text() 跟踪。
    """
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

        m = _JOB_ID_RE.findall((r.stdout or "") + " " + (r.stderr or ""))
        return m[-1] if m else None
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
