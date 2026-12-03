# -*- coding: utf-8 -*-
"""
发票打印助手 —— 拖入图片或 PDF，自动排成 A4 一页两张，带页边距，可直接打印。

主程序。打包命令见 build.bat / README.md。
"""

from __future__ import annotations

import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

import core
import printer

APP_NAME = "发票打印助手"

# 界面字体：Windows 用微软雅黑，macOS 用苹方
UI_FONT = "PingFang SC" if sys.platform == "darwin" else "Microsoft YaHei UI"

# 拖拽支持（可选依赖，缺了也能用「添加图片」按钮）
try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    HAS_DND = True
except Exception:
    HAS_DND = False


def parse_drop_data(data: str):
    """tkdnd 返回的路径串可能带 {} 包裹的多段，这里拆成列表。"""
    out, buf, in_brace = [], "", False
    for ch in data:
        if ch == "{":
            in_brace = True
        elif ch == "}":
            in_brace = False
            if buf:
                out.append(buf)
                buf = ""
        elif ch == " " and not in_brace:
            if buf:
                out.append(buf)
                buf = ""
        else:
            buf += ch
    if buf:
        out.append(buf)
    return out


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        # 每项：{path, label, image}
        self.items = []
        self._preview_job = None
        self._page_index = 0
        self._printing = False   # 正在发送/等待打印，用于防止连点重复提交

        root.title(f"{APP_NAME} · A4 一页两张")
        root.geometry("1000x760")
        root.minsize(880, 640)

        self._build_vars()
        self._build_ui()
        self._setup_dnd()
        self.refresh_list()
        self.schedule_preview()

    # ------------------------------------------------------------------ 变量

    def _build_vars(self):
        self.margin_var = tk.StringVar(value="12")
        self.gutter_var = tk.StringVar(value="6")
        self.per_page_var = tk.StringVar(value="2 张（上下）")
        self.fit_mode_var = tk.StringVar(value=core.FIT_FILL)
        self.cutline_var = tk.BooleanVar(value=False)
        self.dpi_var = tk.IntVar(value=300)
        self.printer_var = tk.StringVar(value=printer.default_printer() or "（未检测到打印机）")
        self.status_var = tk.StringVar(value="把发票图片或 PDF 拖进窗口，或点「添加文件」")
        self.page_var = tk.StringVar(value="0 / 0")

    # ------------------------------------------------------------------ 界面

    def _build_ui(self):
        root = self.root
        root.columnconfigure(0, weight=0)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)

        # ---- 顶部工具条 ----
        bar = ttk.Frame(root, padding=(12, 10, 12, 6))
        bar.grid(row=0, column=0, columnspan=2, sticky="ew")

        ttk.Button(bar, text="添加文件", command=self.add_files).pack(side="left")
        ttk.Button(bar, text="移除选中", command=self.remove_selected).pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="清空", command=self.clear_all).pack(side="left", padx=(6, 0))

        ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=12)

        ttk.Label(bar, text="页边距").pack(side="left")
        ttk.Spinbox(bar, from_=0, to=40, increment=1, width=4,
                    textvariable=self.margin_var, command=self.schedule_preview).pack(side="left", padx=(4, 10))
        ttk.Label(bar, text="mm").pack(side="left", padx=(0, 10))

        ttk.Label(bar, text="中缝").pack(side="left")
        ttk.Spinbox(bar, from_=0, to=40, increment=1, width=4,
                    textvariable=self.gutter_var, command=self.schedule_preview).pack(side="left", padx=(4, 10))
        ttk.Label(bar, text="mm").pack(side="left", padx=(0, 10))

        ttk.Label(bar, text="每页").pack(side="left")
        cb = ttk.Combobox(bar, textvariable=self.per_page_var, width=11, state="readonly",
                          values=["2 张（上下）", "1 张"])
        cb.pack(side="left", padx=(4, 10))
        cb.bind("<<ComboboxSelected>>", lambda e: self.schedule_preview())

        ttk.Label(bar, text="精度").pack(side="left")
        cb2 = ttk.Combobox(bar, textvariable=self.dpi_var, width=5, state="readonly",
                           values=[200, 300, 400, 600])
        cb2.pack(side="left", padx=(4, 0))

        # ---- 左侧文件列表 ----
        left = ttk.Frame(root, padding=(12, 0, 6, 0))
        left.grid(row=1, column=0, sticky="nsew")
        left.rowconfigure(1, weight=1)
        left.columnconfigure(0, weight=1)

        ttk.Label(left, text="已添加（按顺序两张一组）").grid(row=0, column=0, sticky="w", pady=(0, 4))

        box = ttk.Frame(left)
        box.grid(row=1, column=0, sticky="nsew")
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)

        self.listbox = tk.Listbox(box, activestyle="none", width=30,
                                  selectmode="extended", exportselection=False)
        self.listbox.grid(row=0, column=0, sticky="nsew")
        sb = ttk.Scrollbar(box, orient="vertical", command=self.listbox.yview)
        sb.grid(row=0, column=1, sticky="ns")
        self.listbox.configure(yscrollcommand=sb.set)

        opts = ttk.LabelFrame(left, text="缩放方式", padding=(10, 4, 10, 8))
        opts.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        ttk.Radiobutton(opts, text="填满半页（推荐）", value=core.FIT_FILL,
                        variable=self.fit_mode_var,
                        command=self.schedule_preview).grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(opts, text="按原尺寸，不放大", value=core.FIT_NATIVE,
                        variable=self.fit_mode_var,
                        command=self.schedule_preview).grid(row=1, column=0, sticky="w", pady=(2, 0))
        ttk.Checkbutton(opts, text="打印裁切线",
                        variable=self.cutline_var,
                        command=self.schedule_preview).grid(row=2, column=0, sticky="w", pady=(6, 0))

        # ---- 右侧预览 ----
        right = ttk.Frame(root, padding=(6, 0, 12, 0))
        right.grid(row=1, column=1, sticky="nsew")
        right.rowconfigure(0, weight=1)
        right.columnconfigure(0, weight=1)

        self.canvas = tk.Canvas(right, width=430, height=608, bg="#f0f0f0",
                                highlightthickness=1, highlightbackground="#d0d0d0")
        self.canvas.grid(row=0, column=0, sticky="n")

        nav = ttk.Frame(right)
        nav.grid(row=1, column=0, pady=(6, 0))
        ttk.Button(nav, text="◀", width=3, command=lambda: self.goto_page(-1)).pack(side="left")
        ttk.Label(nav, textvariable=self.page_var, width=12, anchor="center").pack(side="left", padx=8)
        ttk.Button(nav, text="▶", width=3, command=lambda: self.goto_page(1)).pack(side="left")

        # ---- 底部操作条 ----
        bottom = ttk.Frame(root, padding=(12, 8, 12, 12))
        bottom.grid(row=2, column=0, columnspan=2, sticky="ew")

        ttk.Label(bottom, text="打印机").pack(side="left")
        self.printer_cb = ttk.Combobox(bottom, textvariable=self.printer_var, width=30, state="readonly")
        self.printer_cb.pack(side="left", padx=(6, 10))
        self.printer_cb["values"] = printer.available_printers() or [self.printer_var.get()]
        ttk.Button(bottom, text="刷新", width=6, command=self.reload_printers).pack(side="left")
        ttk.Button(bottom, text="队列", width=6,
                   command=self.show_queue).pack(side="left", padx=(6, 0))

        ttk.Button(bottom, text="导出 PDF", command=self.export_pdf).pack(side="right")
        self.print_btn = ttk.Button(bottom, text="打印", command=self.do_print)
        self.print_btn.pack(side="right", padx=(0, 8))

        ttk.Label(root, textvariable=self.status_var, anchor="w",
                  padding=(14, 0, 14, 8), foreground="#555").grid(
            row=3, column=0, columnspan=2, sticky="ew")

        for var in (self.margin_var, self.gutter_var):
            var.trace_add("write", lambda *_: self.schedule_preview())

    def _setup_dnd(self):
        if not HAS_DND:
            self.status_var.set("未启用拖拽（缺 tkinterdnd2），请用「添加文件」按钮")
            return
        try:
            for w in (self.root, self.listbox, self.canvas):
                w.drop_target_register(DND_FILES)
                w.dnd_bind("<<Drop>>", self.on_drop)
        except Exception as e:
            self.status_var.set(f"拖拽初始化失败：{e}")

    # ------------------------------------------------------------------ 数据

    def _layout(self, dpi: int) -> core.Layout:
        try:
            margin = float(self.margin_var.get())
        except ValueError:
            margin = 12.0
        try:
            gutter = float(self.gutter_var.get())
        except ValueError:
            gutter = 6.0
        return core.Layout(
            margin_mm=max(0.0, margin),
            gutter_mm=max(0.0, gutter),
            per_page=1 if self.per_page_var.get().startswith("1") else 2,
            dpi=dpi,
            fit_mode=self.fit_mode_var.get() or core.FIT_FILL,
            cut_line=bool(self.cutline_var.get()),
        )

    def _images(self):
        return [it["image"] for it in self.items]

    def on_drop(self, event):
        files = [p for p in parse_drop_data(event.data)
                 if p.lower().endswith(core.SUPPORTED_EXTS)]
        if not files:
            self.status_var.set("不支持的文件类型（支持 jpg/png/bmp/tif/webp 和 pdf）")
            return
        self.load_files(files)

    def add_files(self):
        files = filedialog.askopenfilenames(
            title="选择发票文件",
            filetypes=[
                ("发票文件", "*.pdf *.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp"),
                ("PDF", "*.pdf"),
                ("图片", "*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp"),
                ("所有文件", "*.*"),
            ],
        )
        if files:
            self.load_files(list(files))

    def load_files(self, files):
        errors = []
        added = 0
        self.root.config(cursor="watch")
        self.status_var.set("正在读取…")
        self.root.update_idletasks()
        try:
            for p in files:
                try:
                    for label, img in core.load_documents(p):
                        self.items.append({
                            "path": p,
                            "label": os.path.basename(p),
                            "sub": label,
                            "image": img,
                        })
                        added += 1
                except Exception as e:
                    errors.append(f"{os.path.basename(p)}：{e}")
        finally:
            self.root.config(cursor="")

        self.refresh_list()
        self.schedule_preview()
        self.status_var.set(f"已加载 {len(self.items)} 张（本次 +{added}），共 {self._page_count()} 页")
        if errors:
            messagebox.showwarning("部分文件未能载入", "\n".join(errors[:8]))

    def remove_selected(self):
        for i in reversed(list(self.listbox.curselection())):
            if i < len(self.items):
                self.items.pop(i)
        self.refresh_list()
        self._page_index = 0
        self.render_now()

    def clear_all(self):
        self.items.clear()
        self._page_index = 0
        self.refresh_list()
        self.schedule_preview()
        self.status_var.set("已清空")

    def _page_count(self) -> int:
        n = self._layout(300).slots
        return (len(self.items) + n - 1) // n if self.items else 0

    def refresh_list(self):
        self.listbox.delete(0, tk.END)
        for i, it in enumerate(self.items):
            text = f"{i + 1:>2}. {it['label']}"
            if it.get("sub"):
                text += f" · {it['sub']}"
            self.listbox.insert(tk.END, text)

    # ------------------------------------------------------------------ 预览

    def schedule_preview(self):
        if self._preview_job:
            self.root.after_cancel(self._preview_job)
        self._preview_job = self.root.after(220, self._render_preview)

    def render_now(self):
        """立即重绘，用于删除条目这类需要即时反馈的操作。"""
        if self._preview_job:
            self.root.after_cancel(self._preview_job)
            self._preview_job = None
        self._render_preview()

    def _render_preview(self):
        self._preview_job = None
        self.canvas.delete("all")
        # 窗口刚创建时 winfo_width() 返回 1，需要兜底
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cw < 50:
            cw = 430
        if ch < 50:
            ch = 608

        if not self.items:
            self.canvas.create_text(cw // 2, ch // 2,
                                    text="把发票图片或 PDF 拖到这里\n\nPDF 会按页自动拆开，白边自动裁掉",
                                    fill="#9a9a9a", justify="center",
                                    font=(UI_FONT, 12))
            self.page_var.set("0 / 0")
            return

        try:
            lay = self._layout(110)
            pages = core.compose(self._images(), lay)
        except Exception as e:
            self.canvas.create_text(cw // 2, ch // 2, text=str(e), fill="#c0392b", width=cw - 40)
            return

        self._page_index = min(self._page_index, len(pages) - 1)
        page = pages[self._page_index]
        self.page_var.set(f"第 {self._page_index + 1} / {len(pages)} 页")

        scale = min(cw / page.width, ch / page.height) * 0.96
        size = (max(1, int(page.width * scale)), max(1, int(page.height * scale)))
        self._photo = ImageTk.PhotoImage(page.resize(size, Image.LANCZOS))
        self.canvas.create_image(cw // 2, ch // 2, image=self._photo)

        self._update_quality_hint()

    def _update_quality_hint(self):
        try:
            lay = self._layout(300)
            imgs = self._images()
            dpis = core.effective_dpis(imgs, lay)
            widths = [core.printed_width_mm(im, lay) for im in imgs]
        except Exception:
            return
        if not dpis:
            return

        worst = min(dpis)
        wmin, wmax = min(widths), max(widths)
        if wmax - wmin < 0.5:
            size_txt = f"每张宽 {wmin / 10:.1f}cm"
        else:
            size_txt = f"每张宽 {wmin / 10:.1f}–{wmax / 10:.1f}cm"

        if worst >= 240:
            level = "清晰"
        elif worst >= 150:
            level = "尚可"
        else:
            level = "偏软，凑近看会糊"

        self.status_var.set(
            f"{len(self.items)} 张 / {self._page_count()} 页 · {size_txt} · "
            f"最低 {worst:.0f}dpi（{level}）"
        )

    def goto_page(self, delta: int):
        if not self.items:
            return
        total = self._page_count()
        self._page_index = max(0, min(total - 1, self._page_index + delta))
        self._render_preview()

    # ------------------------------------------------------------------ 输出

    def _build_pages(self):
        if not self.items:
            messagebox.showinfo(APP_NAME, "还没有添加文件。")
            return None
        try:
            lay = self._layout(self.dpi_var.get() or 300)
            self.root.config(cursor="watch")
            self.status_var.set("正在渲染…")
            self.root.update_idletasks()
            return core.compose(self._images(), lay)
        except Exception as e:
            messagebox.showerror("排版失败", str(e))
            return None
        finally:
            self.root.config(cursor="")

    # ------------------------------------------------------------------ 打印

    def _set_printing(self, busy: bool, text: str = ""):
        self._printing = busy
        try:
            self.print_btn.configure(state="disabled" if busy else "normal")
        except Exception:
            pass
        if text:
            self.status_var.set(text)
        self.root.config(cursor="watch" if busy else "")

    def do_print(self):
        if self._printing:
            return
        pages = self._build_pages()
        if pages is None:
            return

        name = (self.printer_var.get() or "").strip()
        if not name or name.startswith(("（", "(")):
            messagebox.showwarning(APP_NAME, "没有检测到打印机。\n\n请点「刷新」重新扫描，"
                                             "或改用「导出 PDF」再用系统阅读器打印。")
            return

        # 发出去之前先体检：队列是否已堆积、打印机是否被停用
        health = printer.printer_health(name)
        note = ""
        if health["state"]:
            note = f"\n\n打印机当前状态：{health['state']}"
        if health["pending"]:
            ans = messagebox.askyesnocancel(
                "队列里还有任务",
                f"这台打印机还有 {health['pending']} 个任务没有完成，"
                f"说明之前的打印可能没出来。{note}\n\n"
                "是：清空队列，再打印这一份\n"
                "否：新的任务排在它们后面一起打\n"
                "取消：什么都不做（先去看打印机）",
            )
            if ans is None:
                self.status_var.set("已取消打印")
                return
            if ans:
                n = printer.cancel_jobs(name)
                self.status_var.set(f"已清空 {n} 个旧任务，正在重新发送…")
        elif health["disabled"]:
            if not messagebox.askyesno(
                "打印机已停用",
                f"系统里这台打印机处于停用状态。{note}\n\n仍要尝试发送吗？",
            ):
                self.status_var.set("已取消打印")
                return

        self._set_printing(True, f"正在发送 {len(pages)} 页…")
        self.root.update_idletasks()
        try:
            job = printer.print_pages(pages, name, job_name="发票打印",
                                      dpi=self.dpi_var.get() or 300)
        except Exception as e:
            self._set_printing(False, "发送失败")
            if messagebox.askyesno("无法直接打印",
                                   f"{e}\n\n要改为导出 PDF 再自行打印吗？"):
                self.export_pdf()
            return

        short = job.rsplit("-", 1)[-1] if job else ""
        self._set_printing(True, f"已发送 {len(pages)} 页（任务 {short or '—'}），等待打印机接收…")
        self.root.after(800, self._watch_job, job, name, 0, len(pages), False)

    def _watch_job(self, job_id: str, name: str, ticks: int, page_count: int, seen: bool = False):
        """跟踪任务：真出纸了才说成功，卡住就提示，不再假装「已发送」。

        纯 root.after 轮询，不开线程 —— Tk 不是线程安全的，跨线程调 after 会崩。
        """
        if not job_id:                      # Windows 拿不到任务号，如实说明
            self._set_printing(False, f"已发送 {page_count} 页，请在系统打印队列查看进度")
            return
        try:
            in_queue = job_id in printer.pending_jobs(name)
        except Exception as e:
            self._set_printing(False, f"已发送 {page_count} 页（状态查询失败：{e}）")
            return

        if not in_queue:
            if seen:                        # 之前见过，现在没了 = 打完了
                self._set_printing(False, f"已发送 {page_count} 页，任务已完成")
            else:                           # 首次查询就没见着，不能断言已完成
                self._set_printing(False, f"已发送 {page_count} 页，未在队列中停留（已直接送往打印机）")
            return

        text = ""
        try:
            text = printer.job_text(job_id)
        except Exception:
            pass

        if ticks >= 8:                      # 约 10 秒还没被打印机取走
            self._print_stuck(job_id, name, text)
            return

        self.status_var.set(f"排队中 · {text or '等待打印机接收'}")
        self.root.after(1200, self._watch_job, job_id, name, ticks + 1, page_count, True)

    def _print_stuck(self, job_id: str, name: str, text: str):
        self._set_printing(False, "打印机没有响应，任务仍在队列中")
        detail = f"\n\n系统给出的状态：{text}" if text else ""
        if messagebox.askyesno(
            "打印机没有响应",
            f"任务已经进入系统打印队列，但打印机一直没来取。{detail}\n\n"
            "常见原因：打印机休眠 / 缺纸 / 卡纸 / 脱机，或者网络断了。\n\n"
            "要取消这个任务吗？\n"
            "选「是」：取消它，去检查打印机\n"
            "选「否」：保留，打印机恢复后会自动打出来",
        ):
            printer.cancel_jobs(name, only_stuck=True)
            self.status_var.set("已取消排队中的任务")

    def show_queue(self):
        name = (self.printer_var.get() or "").strip()
        jobs = printer.pending_jobs(name)
        win = tk.Toplevel(self.root)
        win.title("打印队列")
        win.transient(self.root)
        win.geometry("640x320")

        ttk.Label(win, padding=(12, 10, 12, 0),
                  text=f"{name or '（未选择打印机）'}：{len(jobs)} 个任务").pack(anchor="w")
        box = tk.Listbox(win, font=(UI_FONT, 12))
        box.pack(fill="both", expand=True, padx=12, pady=8)
        for j in jobs:
            box.insert("end", f"{j}    {printer.job_text(j)}")

        bar = ttk.Frame(win, padding=(12, 0, 12, 12))
        bar.pack(fill="x")
        ttk.Button(bar, text="关闭", command=win.destroy).pack(side="right")
        if jobs:
            def clear_all():
                if messagebox.askyesno("清空队列", f"取消全部 {len(jobs)} 个任务？", parent=win):
                    printer.cancel_jobs(name)
                    win.destroy()
                    self.status_var.set("已清空打印队列")

            ttk.Button(bar, text="取消全部任务", command=clear_all).pack(side="right", padx=(0, 8))

    def export_pdf(self):
        pages = self._build_pages()
        if pages is None:
            return
        path = filedialog.asksaveasfilename(
            title="保存 PDF", defaultextension=".pdf",
            initialfile="发票_一页两张.pdf",
            filetypes=[("PDF 文件", "*.pdf")],
        )
        if not path:
            return
        try:
            core.save_pdf(pages, path, self.dpi_var.get() or 300)
            self.status_var.set(f"已导出：{path}")
            if messagebox.askyesno("导出完成", f"已保存到：\n{path}\n\n现在打开它去打印吗？"):
                printer.open_with_default_app(path)
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    def reload_printers(self):
        items = printer.available_printers()
        if not items:
            self.printer_var.set("（未检测到打印机）")
            self.printer_cb["values"] = [self.printer_var.get()]
            return
        self.printer_cb["values"] = items
        if self.printer_var.get() not in items:
            self.printer_var.set(printer.default_printer() or items[0])


def main():
    # 让 Windows 上的界面不糊
    if sys.platform.startswith("win"):
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    root = TkinterDnD.Tk() if HAS_DND else tk.Tk()
    # Windows 用 vista 主题，macOS 用原生 aqua（默认即是，失败也无妨）
    for theme in (("vista", "winnative") if sys.platform.startswith("win") else ("aqua",)):
        try:
            ttk.Style(root).theme_use(theme)
            break
        except Exception:
            continue
    App(root)
    root.mainloop()


def _crash_guard():
    """打包成无控制台 exe 后，异常不能被静默吞掉，写日志并弹窗。"""
    import traceback

    try:
        main()
    except Exception:
        detail = traceback.format_exc()
        log = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "错误日志.txt")
        try:
            with open(log, "w", encoding="utf-8") as f:
                f.write(detail)
        except Exception:
            log = "（日志写入失败）"
        try:
            from tkinter import messagebox as mb

            r = tk.Tk()
            r.withdraw()
            mb.showerror(APP_NAME, f"程序启动失败：\n\n{detail[-1200:]}\n\n日志：{log}")
            r.destroy()
        except Exception:
            pass
        raise


if __name__ == "__main__":
    _crash_guard()
