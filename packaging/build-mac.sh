#!/bin/zsh
# 一键打包 Claude Pet 为 macOS .app + .dmg(包名/Info.plist 带版本+日期)
# 用法: ./packaging/build-mac.sh
set -e
cd "$(dirname "$0")/.."

# 版本取自 pet.py 的 APP_VERSION,日期是构建当天 → 区分不同版本
VER=$(.venv/bin/python -c "import re;print(re.search(r'APP_VERSION\s*=\s*\"([^\"]+)\"',open('pet.py').read()).group(1))")
DATE=$(date +%Y%m%d)
echo "▸ 版本 v$VER  构建日期 $DATE"

echo "▸ 确保依赖(PyInstaller)"
.venv/bin/python -c "import PyInstaller" 2>/dev/null || .venv/bin/pip install --quiet pyinstaller

echo "▸ 清理旧产物"
# Finder 会在 dist 里反复生成 .DS_Store,跟 rm 撞会报 Directory not empty,重试兜底
rm -rf build dist 2>/dev/null || rm -rf build dist 2>/dev/null || true

echo "▸ PyInstaller 构建 .app"
.venv/bin/pyinstaller claude-pet.spec --noconfirm

APP="dist/Claude Pet.app"
[ -d "$APP" ] || { echo "✗ 构建失败,没生成 $APP"; exit 1; }

# PyInstaller 会把 QtWebEngineCore.framework 的 Helpers(QtWebEngineProcess.app)和真正的
# Resources(icudtl.dat/*.pak/locales)错放进 Versions/Resources/,顶层符号链接指向的
# Versions/A/ 里却没有 → 打包版启动即 qFatal 崩("could not find Qt WebEngine Process/resources")。
# 挪回 Versions/A/ 即修复(后面 codesign 会重签)。
FW="$APP/Contents/Frameworks/PySide6/Qt/lib/QtWebEngineCore.framework"
if [ -d "$FW/Versions/Resources" ]; then
  echo "▸ 修复 QtWebEngineCore.framework 布局(PyInstaller 错放 Helpers/Resources)"
  if [ -d "$FW/Versions/Resources/Helpers" ] && [ ! -e "$FW/Versions/A/Helpers" ]; then
    mv "$FW/Versions/Resources/Helpers" "$FW/Versions/A/Helpers"
  fi
  if [ -d "$FW/Versions/Resources/Resources" ]; then
    ditto "$FW/Versions/Resources/Resources" "$FW/Versions/A/Resources"
    rm -rf "$FW/Versions/Resources/Resources"
  fi
  rmdir "$FW/Versions/Resources" 2>/dev/null || true
fi
[ -e "$FW/Helpers/QtWebEngineProcess.app/Contents/MacOS/QtWebEngineProcess" ] \
  || { echo "✗ QtWebEngineProcess 缺失,包不可用"; exit 1; }
[ -e "$FW/Resources/qtwebengine_resources.pak" ] \
  || { echo "✗ WebEngine 资源缺失,包不可用"; exit 1; }

echo "▸ 瘦身:剔除 DevTools 资源包(11MB) + 语言包只留中英(省 ~42MB)"
rm -f "$FW/Resources/qtwebengine_devtools_resources.pak"
find "$FW/Resources/qtwebengine_locales" -name "*.pak" \
  ! -name "zh-CN.pak" ! -name "en-US.pak" -delete 2>/dev/null || true

echo "▸ 写版本+日期进 Info.plist"
PLIST="$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VER" "$PLIST" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Add :CFBundleShortVersionString string $VER" "$PLIST"
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion $DATE" "$PLIST" 2>/dev/null \
  || /usr/libexec/PlistBuddy -c "Add :CFBundleVersion string $DATE" "$PLIST"

echo "▸ 去除隔离属性 + ad-hoc 重签(改了 plist)"
xattr -cr "$APP" || true
codesign --force --deep -s - "$APP" 2>/dev/null || true

echo "▸ 组装 DMG 内容(App +「已损坏」一键修复脚本)"
# Apple Silicon 对下载的 ad-hoc 签名应用直接弹"已损坏,无法打开"(右键打开都无效),
# 只有清除隔离属性(xattr)能解。DMG 里放一个双击即修的脚本,M 系列用户不用碰终端
STAGE="dist/dmg-root"
rm -rf "$STAGE"; mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
cat > "$STAGE/修复「已损坏」提示.command" <<'FIXEOF'
#!/bin/zsh
# Claude Pet 是个人开源项目,未做 Apple 公证(需 $99/年开发者账号)。
# Apple Silicon (M1/M2/M3) 首次打开下载的未公证应用会提示"已损坏,无法打开"。
# 本脚本清除下载隔离属性后帮你打开,只需运行一次。
APP="/Applications/Claude Pet.app"
if [ ! -d "$APP" ]; then
  echo "还没找到 $APP"
  echo "请先把 Claude Pet.app 拖进「应用程序」文件夹,再运行我。"
  read -sk1 "?按任意键关闭"
  exit 1
fi
xattr -cr "$APP" && echo "✓ 已修复,正在打开 Claude Pet…" && open "$APP"
read -sk1 "?按任意键关闭"
FIXEOF
chmod +x "$STAGE/修复「已损坏」提示.command"

echo "▸ 打 .dmg(文件名带版本+日期)"
DMG="dist/ClaudePet-v${VER}-${DATE}.dmg"
rm -f "$DMG"
# ULMO = LZMA 压缩,比 UDZO(zlib) 再小 20-30%;macOS 10.15+ 都能挂载
hdiutil create -volname "Claude Pet v$VER" -srcfolder "$STAGE" -ov -format ULMO "$DMG"
rm -rf "$STAGE"

echo "✓ 完成:"
echo "   App: $APP  (v$VER, build $DATE)"
echo "   DMG: $DMG  ($(du -sh "$DMG" | cut -f1))"
echo
echo "分发给别人:把 $DMG 发过去。对方拖 App 进 Applications;弹「已损坏」就双击 DMG 里的修复脚本。"
