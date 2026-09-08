#!/bin/zsh
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -c "import PySide6" 2>/dev/null || .venv/bin/pip install --quiet --disable-pip-version-check PySide6-Essentials
# 3D 宠物需要 WebEngine(在 Addons 里);装不上也能跑,自动退回 2D 小猫
.venv/bin/python -c "from PySide6 import QtWebEngineQuick" 2>/dev/null || .venv/bin/pip install --quiet --disable-pip-version-check PySide6-Addons || true
# 原会话页面唤醒使用 macOS 辅助功能 API。
.venv/bin/python -c "import ApplicationServices" 2>/dev/null || .venv/bin/pip install --quiet --disable-pip-version-check pyobjc-framework-ApplicationServices
exec .venv/bin/python pet.py "$@"
