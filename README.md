# 发票打印助手

把发票图片拖进窗口 → 自动排成 **A4 一页两张** → 留好页边距 → 直接打印或导出 PDF。

- 支持拖拽（也可用「添加图片」按钮）
- 等比缩放适配半页，**默认绝不放大**，从根源上避免「打出来糊」
- 页边距 / 中缝可调，可选打印裁切线
- 直接调用 Windows 打印机（不经过任何阅读器软件），也能导出 PDF
- 打包为单个 exe，目标电脑不需要装 Python

---

## 一、怎么拿到 exe

**我这边在 macOS 上无法直接编译 Windows exe**（PyInstaller 不支持跨平台编译），所以提供两条路，都很快：

### 路线 A：在 Windows 上双击打包（推荐，约 3 分钟）

1. Windows 装 Python 3.10+（python.org 下载，安装时**务必勾选 `Add python.exe to PATH`**）
2. 把整个 `发票打印助手` 文件夹拷到 Windows
3. 双击 `build.bat`
4. 结束后 exe 在 `dist\发票打印助手.exe`

以后直接把这一个 exe 拷给别人就行，对方电脑不用装 Python。

> 只想先试试不打包：双击 `run_dev.bat`，直接跑源码。

### 路线 B：用 GitHub Actions 云端打包（本机不用装 Python）

1. 新建一个 GitHub 仓库，把本文件夹（含 `.github/workflows/build.yml`）推上去
2. 推上去就自动触发构建；也可以在仓库 **Actions → build-windows-exe → Run workflow** 手动触发
3. 构建完成后，在该次运行的 **Artifacts** 里下载 `invoice-printer-windows.zip`，解压即得 exe

若文件夹放在仓库子目录（比如 `invoice-printer/`），把 workflow 里三处 `run:` 加上 `working-directory: invoice-printer` 即可。

---

## 二、使用

1. 打开 exe，把发票图片拖进窗口（支持 jpg / jpeg / png / bmp / tif / webp）
2. 列表里按顺序两张一组，右侧实时预览排版结果
3. 需要时调参数（见下）
4. 点 **打印**，或 **导出 PDF** 后自己打

| 参数 | 默认 | 说明 |
|---|---|---|
| 页边距 | 12 mm | 四周留白 |
| 中缝 | 6 mm | 上下两张之间的间距 |
| 每页 | 2 张（上下） | 也可选 1 张整页 |
| 精度 | 300 dpi | 渲染分辨率，600 更清晰但更慢 |
| 允许放大填满格子 | 关 | 打开后小图会拉大填满，会糊，一般别开 |
| 打印裁切线 | 关 | 在中缝画浅灰虚线，方便裁纸 |

状态栏会实时告诉你**最低有效清晰度**：

- ≥ 240 dpi：清晰度良好
- 150–240 dpi：可以接受
- < 150 dpi：有图被放大了，打印偏模糊

---

## 三、为什么这样设计能防模糊

关键在 `core.Layout.allow_upscale`。默认 `False` 时，缩放比取

```
scale = min(格子宽/图宽, 格子高/图高, 1.0)
```

那个 `1.0` 就是天花板：**图片最多按原始像素 1:1 打印，永远不会被拉伸放大**。所以一张 800px 宽的微信截图，落在纸上就是 800/300 英寸 ≈ 6.8cm，小而清楚，而不是糊成一整页。

反过来，一张 2835×1654 的 300dpi 扫描件会从 24cm 缩到 18.6cm 刚好放进半页，清晰度反而更高（约 387 dpi）。

---

## 四、目录结构

```
发票打印助手/
├── app.py              # 界面（tkinter + tkinterdnd2 拖拽）
├── core.py             # 排版核心：缩放、分页、PDF 输出（纯逻辑，可单测）
├── printer.py          # Windows 打印：win32print + ImageWin，直接送打印机
├── requirements.txt
├── app.spec            # PyInstaller 配置（单文件、无控制台）
├── build.bat           # 一键打包
├── run_dev.bat         # 不打包直接运行
├── .github/workflows/build.yml
└── 示例_排版效果.pdf    # 用假发票跑出来的效果样张
```

## 五、常见问题

**拖进去没反应？**
先确认 `pip install tkinterdnd2` 成功；万一拖拽初始化失败，状态栏会提示，此时用「添加图片」按钮即可，功能不受影响。

**点打印报错？**
多半是没检测到打印机或驱动异常，程序会问你要不要改为导出 PDF —— 选「是」，用系统 PDF 阅读器 Ctrl+P 一样能打。

**杀毒软件报毒 / 提示未知发布者？**
PyInstaller 单文件包的常见误报，代码全在这里可以自己审。介意的话改用「导出 PDF」路线，或自己装 Python 用 `run_dev.bat`。

**能处理 PDF 发票吗？**
当前只吃图片。发票如果是 PDF/OFD，其实不需要本工具——直接打印时选「每张纸 2 页」即可，矢量且不变形。

**想要 A4 横向、左右并排两票？**
改 `core.Layout` 里的 `page_mm=(297, 210)` 并把 `per_page` 拆成两列排版即可，需要的话我可以补。
