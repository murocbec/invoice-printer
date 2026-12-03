# 发票打印助手

把发票图片拖进窗口 → 自动排成 **A4 一页两张** → 留好页边距 → 直接打印或导出 PDF。

- 支持拖拽，图片和 **PDF** 都能直接扔进来（PDF 自动按页拆开）
- 自动裁掉白色页边，PDF 里的小票印在大页面上也能铺满半页
- 等比缩放适配半页，**预览什么样打印就什么样**（几何偏差 < 0.1%）
- 可切换「填满半页」/「按原尺寸不放大」，状态栏实时报打印宽度和有效清晰度
- 页边距 / 中缝可调，可选打印裁切线
- 直接调用 Windows 打印机（不经过任何阅读器软件），也能导出 PDF
- 打包为单个 exe，目标电脑不需要装 Python

---

## 一、怎么拿到可执行文件

Windows 出 `.exe`（单文件），macOS 出 `.app`。PyInstaller 只能在本平台编译，所以两个平台各有两条路。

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


### macOS

**路线 A：本机打包（推荐，约 1 分钟）**

```sh
sh build_mac.sh
```

要求装过 Python 3.10+（macOS 自带的 python3 若缺 tkinter，用 `brew install python-tk` 补）。
产物在 `dist/发票打印助手.app`，直接双击即可。

**路线 B：云端打包**
推送到 GitHub 后 `build-macos.yml` 自动执行，在 Actions 里下载 `invoice-printer-macos`。

> 云端下来的包没有代码签名，浏览器下载后会被 Gatekeeper 拦住。
> 右键点应用 →「打开」，或执行一次：
> `xattr -dr com.apple.quarantine 发票打印助手.app`
> 本机自己打包的没有这个限制。

**mac 上的打印方式**和 Windows 不同：生成标准 A4 PDF 后交给系统打印队列（`lp`），
纸张固定 A4、自动适页，不需要装任何阅读器。


---

## 二、使用

1. 打开 exe，把发票文件拖进窗口
   - 图片：jpg / jpeg / png / bmp / tif / tiff / webp
   - PDF：按页自动拆成多张，一个 10 页的 PDF 直接得到 5 张 A4
   - OFD 暂不支持，见文末说明
2. 列表里按顺序两张一组，右侧实时预览排版结果
3. 需要时调参数（见下）
4. 点 **打印**，或 **导出 PDF** 后自己打

| 参数 | 默认 | 说明 |
|---|---|---|
| 页边距 | 12 mm | 四周留白 |
| 中缝 | 6 mm | 上下两张之间的间距 |
| 每页 | 2 张（上下） | 也可选 1 张整页 |
| 精度 | 300 dpi | 渲染分辨率，600 更清晰但更慢 |
| 缩放方式 | 填满半页 | 见下节；另一选项是「按原尺寸，不放大」 |
| 打印裁切线 | 关 | 在中缝画浅灰虚线，方便裁纸 |

状态栏会实时告诉你**打印宽度**和**最低有效清晰度**：

- ≥ 240 dpi：清晰
- 150–240 dpi：尚可
- < 150 dpi：偏软，凑近看会糊

---

## 三、两种缩放方式

**填满半页（默认）**：等比缩放到刚好填满格子的一边。不管原图多少像素，打出来都占满半页。
低分辨率图会被放大，糊不糊看状态栏的 dpi —— 1000px 宽的图铺满 18.6cm 约 150dpi，正常阅读没问题；400px 的缩略图就会明显糊。

**按原尺寸，不放大**：按图片自带的 dpi 标记推算物理尺寸打印，没标记就按 300dpi 算。
这类图不会被拉伸放大，绝对清晰，但原图像素越少打出来越小 —— 1090px 的图只会占 9.2cm 宽。

> 关键：**预览和打印的几何完全一致**（实测偏差 0.07%，纯取整误差）。所有尺寸先在毫米空间算好，渲染时才按 dpi 换算像素，所以换个精度、换台打印机，比例都不会变。

---

## 四、目录结构

```
发票打印助手/
├── app.py              # 界面（tkinter + tkinterdnd2 拖拽）
├── core.py             # 排版核心：缩放、分页、PDF 输出（纯逻辑，可单测）
├── printer.py          # Windows 打印：win32print + ImageWin，直接送打印机
├── requirements.txt
├── app.spec            # PyInstaller 配置（Windows，单文件）
├── app_mac.spec        # PyInstaller 配置（macOS，.app）
├── build.bat           # Windows 一键打包
├── build_mac.sh        # macOS 一键打包
├── run_dev.bat         # 不打包直接运行
├── .github/workflows/build.yml        # Windows 云端构建
├── .github/workflows/build-macos.yml  # macOS 云端构建
└── 示例_排版效果.pdf    # 用假发票跑出来的效果样张
```

## 五、常见问题

**拖进去没反应？**
先确认 `pip install tkinterdnd2` 成功；万一拖拽初始化失败，状态栏会提示，此时用「添加图片」按钮即可，功能不受影响。

**点打印报错？**
多半是没检测到打印机或驱动异常，程序会问你要不要改为导出 PDF —— 选「是」，用系统 PDF 阅读器 Ctrl+P 一样能打。

**macOS 提示「无法验证开发者」？**
应用没有代码签名。右键点应用 →「打开」→ 再点「打开」即可；或执行 `xattr -dr com.apple.quarantine 发票打印助手.app`。

**杀毒软件报毒 / 提示未知发布者？**
PyInstaller 单文件包的常见误报，代码全在这里可以自己审。介意的话改用「导出 PDF」路线，或自己装 Python 用 `run_dev.bat`。

**OFD 为什么不行？**
OFD 是国内自定格式，开源渲染器对印章、字体、版式的还原度不稳定。发票是财务凭证，宁可明确告诉你「不支持」，也不要悄悄渲出一张盖章位置错位的票。请在电子税务局重新下载时选「PDF 格式」，或先用 OFD 阅读器另存为 PDF 再拖进来。

**PDF 和图片哪个效果好？**
PDF 好得多。PDF 是矢量的，程序会按需重新渲染：先按 300dpi 渲染并裁掉白边，如果裁完还不够清晰（比如小票印在大页面上），会自动提高倍数重新渲染一次，上限 4 倍。实测 A4 页面上 1200px 宽的票，处理完是 2401px、填入半页后 327dpi。图片只能吃它自己的分辨率。

**想要 A4 横向、左右并排两票？**
改 `core.Layout` 里的 `page_mm=(297, 210)` 并把 `per_page` 拆成两列排版即可，需要的话我可以补。
