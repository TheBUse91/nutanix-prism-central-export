@echo off
REM Build PrismTool.exe on Windows (needs Python 3.9+ installed; build from a short path such as C:\PrismTool, internet access to PyPI).
REM Run from this folder: build_exe.bat   ->  result in dist\PrismTool.exe
cd /d "%~dp0"
python -m venv .venv || goto :err
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt -r ..\prism-discovery\requirements.txt pyinstaller || goto :err
pyinstaller --noconfirm --onefile --windowed --name PrismTool ^
  --paths ..\prism-discovery --hidden-import prism_discovery --hidden-import pc_stats --hidden-import prism_gui --hidden-import yaml ^
  prism_tool.py || goto :err
echo.
echo OK: dist\PrismTool.exe
goto :eof
:err
echo Build failed.
exit /b 1
