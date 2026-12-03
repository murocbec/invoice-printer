#!/bin/sh
# macOS 一键打包：产出 dist/发票打印助手.app
set -e
cd "$(dirname "$0")"

echo "[1/2] 安装依赖…"
python3 -m pip install --upgrade pip >/dev/null
python3 -m pip install -r requirements.txt

echo "[2/2] 打包 .app…"
python3 -m PyInstaller --noconfirm --clean app_mac.spec

echo
echo "完成：dist/发票打印助手.app"
echo "直接双击即可运行；要分发给别人，压缩后发，对方首次打开需右键 →「打开」。"
open dist
