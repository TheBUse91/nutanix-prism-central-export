#!/usr/bin/env bash
# Build ./dist/PrismTool on Linux or macOS (a Windows .exe must be built on Windows: build_exe.bat).
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv && . .venv/bin/activate
pip install -q -r requirements.txt -r ../prism-discovery/requirements.txt pyinstaller
pyinstaller --noconfirm --onefile --windowed --name PrismTool \
  --paths ../prism-discovery --hidden-import prism_discovery --hidden-import pc_stats --hidden-import prism_gui --hidden-import yaml prism_tool.py
echo "OK: dist/PrismTool"
