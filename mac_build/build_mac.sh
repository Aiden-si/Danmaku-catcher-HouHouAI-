#!/bin/bash
# 噜噜助手 macOS 一键构建脚本（在苹果电脑上运行）
# 用法：解压项目到 Mac，打开终端 cd 进目录，执行： bash mac_build/build_mac.sh
set -e
cd "$(dirname "$0")/.."

echo "==> [1/5] 检查 Python3（建议 3.10 及以上）"
python3 --version

echo "==> [2/5] 创建虚拟环境并安装依赖"
if [ ! -d .venv-mac ]; then
    python3 -m venv .venv-mac
fi
source .venv-mac/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
pip install pyinstaller

echo "==> [3/5] 安装 Playwright 的 Chromium（抖音扫码采集必需）"
python -m playwright install chromium

echo "==> [4/5] 编译 .app（图标使用噜噜助手 icns）"
rm -rf mac_build/_tmp
pyinstaller --noconfirm --clean --onefile --windowed \
    --name "HouHouAI" \
    --icon "assets/lulu-monkey.icns" \
    --distpath "mac_build/_tmp" \
    --workpath "mac_build/_tmp/work" \
    --specpath "mac_build/_tmp" \
    main.py

echo "==> [5/5] 整理交付目录（程序 + 同级资源）"
OUT="mac_build/output"
rm -rf "$OUT"
mkdir -p "$OUT"
cp -R "mac_build/_tmp/HouHouAI.app" "$OUT/"
cp -R assets "$OUT/assets"
cp -R vendor "$OUT/vendor"
cp settings.json "$OUT/settings.json"
rm -rf mac_build/_tmp

echo ""
echo "✅ 构建完成！产物："
echo "   $(pwd)/$OUT/HouHouAI.app"
echo "   双击即可运行。首次使用抖音采集会弹出浏览器扫码；退出程序后登录态自动清除，下次仍要重新扫码。"
