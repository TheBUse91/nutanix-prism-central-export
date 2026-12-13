@echo off
REM Build PrismTool.exe on Windows (needs Python 3.9+ installed; build from a short path such as C:\PrismTool, internet access to PyPI).
REM Run from this folder: build_exe.bat   ->  result in dist\PrismTool.exe
cd /d "%~dp0"
REM Check the folder layout first (see docs\01-installation.md, step 2).
set MISSING=
for %%F in (prism_tool.py prism_gui.py pc_export.py pc_stats.py requirements.txt) do if not exist "%%F" set MISSING=1& echo MISSING / MANQUANT : %CD%\%%F
for %%F in (prism_discovery.py requirements.txt) do if not exist "..\prism-discovery\%%F" set MISSING=1& echo MISSING / MANQUANT : %CD%\..\prism-discovery\%%F
if defined MISSING (
  echo.
  echo build_exe.bat must be INSIDE the prism-export folder, and the prism-discovery folder
  echo must be NEXT TO prism-export. See docs\01-installation.md, step 2.
  echo build_exe.bat doit etre DANS le dossier prism-export, et le dossier prism-discovery
  echo doit etre A COTE de prism-export.
  goto :err
)
python -m venv .venv || goto :err
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt -r ..\prism-discovery\requirements.txt pyinstaller || goto :err
pyinstaller --noconfirm --onefile --windowed --name PrismTool ^
  --paths ..\prism-discovery --hidden-import prism_discovery --hidden-import pc_stats --hidden-import prism_gui --hidden-import yaml ^
  prism_tool.py || goto :err
echo.
echo OK: dist\PrismTool.exe
pause
goto :eof
:err
echo Build failed.
pause
exit /b 1
