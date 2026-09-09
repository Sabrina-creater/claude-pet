# -*- mode: python ; coding: utf-8 -*-
# PyInstaller 打包 Claude Pet 为 macOS .app(onedir + BUNDLE)
# 构建:  .venv/bin/pyinstaller claude-pet.spec --noconfirm
from pathlib import Path
import re

proj = Path(SPECPATH)
ICON = str(proj / "packaging" / "claude-pet.icns")

# 版本号单一来源:从 pet.py 的 APP_VERSION 解析,免得这里写死后跟 CHANGELOG 漂移
_vm = re.search(r'APP_VERSION\s*=\s*["\']([^"\']+)["\']', (proj / "pet.py").read_text(encoding="utf-8"))
APP_VERSION = _vm.group(1) if _vm else "0.0.0"

# qml/ 与 web/ 整目录打进包,运行时由 resource_dir()(sys._MEIPASS)定位
datas = [
    (str(proj / "qml"), "qml"),
    (str(proj / "web"), "web"),
    (str(proj / "bridge"), "bridge"),
]

# 动态 import 的模块 PyInstaller 静态分析看不到,显式声明
hiddenimports = [
    "PySide6.QtWebEngineQuick",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebChannel",
    "PySide6.QtQuick",
    "PySide6.QtQml",
    "objc", "Foundation", "AppKit", "CoreFoundation",  # 悬浮窗/隐藏 Dock
    "ApplicationServices", "HIServices",  # 原会话页面的辅助功能定位与发送
    "Vision", "AVFoundation", "CoreMedia", "Quartz", "PIL.Image",  # 本地 AI 抠图(matting.py)
]

# 明显用不到的重模块,减体积(WebEngine 相关的一律不碰,免得拆坏)
# 注意:PIL 不能排除 —— matting.py 用它合成动画 WebP(v1.4.2 起)
excludes = [
    "tkinter", "matplotlib", "numpy",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DExtras",
    "PySide6.QtCharts", "PySide6.QtDataVisualization",
    "PySide6.QtSensors", "PySide6.QtSerialPort", "PySide6.QtSql",
    "PySide6.QtTest", "PySide6.QtBluetooth", "PySide6.QtNfc",
]

a = Analysis(
    ["pet.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

# 本地存在也不能进入公开安装包，规则与 .gitignore / 资源说明一致。
private_assets = {"web/assets/cat.glb", "web/assets/dog.glb"}
a.datas = [entry for entry in a.datas if entry[0] not in private_assets]

pyz = PYZ(a.pure)

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Claude Pet",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=ICON,
)

coll = COLLECT(
    exe, a.binaries, a.datas,
    strip=False, upx=False, name="Claude Pet",
)

app = BUNDLE(
    coll,
    name="Claude Pet.app",
    icon=ICON,
    bundle_identifier="com.claudepet.desktop",
    info_plist={
        "LSUIElement": True,            # 后台型:无 Dock 图标(同 hide_dock_icon)
        "NSHighResolutionCapable": True,
        "CFBundleName": "Claude Pet",
        "CFBundleDisplayName": "Claude Pet",
        "CFBundleShortVersionString": APP_VERSION,
        "LSMinimumSystemVersion": "12.0",
    },
)
