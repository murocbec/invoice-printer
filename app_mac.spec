# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（macOS）：产出 dist/发票打印助手.app"""

from PyInstaller.utils.hooks import collect_all

datas, binaries, hiddenimports = [], [], []
for pkg in ("tkinterdnd2", "pypdfium2"):
    _d, _b, _h = collect_all(pkg)
    datas += _d
    binaries += _b
    hiddenimports += _h

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["PIL._tkinter_finder"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["numpy", "scipy", "matplotlib", "pytest", "PyQt5", "PySide6", "win32print", "win32ui"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="InvoicePrinter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="InvoicePrinter",
)

app = BUNDLE(
    coll,
    name="发票打印助手.app",
    icon=None,
    bundle_identifier="com.murocbec.invoiceprinter",
    info_plist={
        "CFBundleDisplayName": "发票打印助手",
        "CFBundleShortVersionString": "1.3.0",
        "CFBundleVersion": "1.3.0",
        "NSHighResolutionCapable": True,
        "LSMinimumSystemVersion": "10.15",
        "NSHumanReadableCopyright": "MIT",
    },
)
