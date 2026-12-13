# 01 – Installation: build PrismTool.exe

This guide starts from zero. You need no knowledge of Python or batch files.

**Simplest: download it.** Open the
[Releases page](https://github.com/TheBUse91/nutanix-prism-central-export/releases/latest),
download `PrismTool.exe` under *Assets*, and you are done. If Windows SmartScreen warns about an
unknown publisher (the file is not signed), click **More info**, then **Run anyway**.

If you prefer to build it yourself from the source code, there are **two ways**:

- **Method A, on your Windows PC** (recommended): install Python once, then double-click
  `build_exe.bat` to make the executable.
- **Method B, on GitHub**: GitHub builds the executable for you, nothing to install.
  You need a (free) GitHub account.

Once built, `PrismTool.exe` is a single file: copy it to any Windows PC and run it there,
**without Python**.

---

## Method A: on your Windows PC

### Step 1: install Python

Python is the language the tool is written in. You need it to *build* the executable, not to
*use* it afterwards.

1. Go to <https://www.python.org/downloads/windows/>.
2. Download the latest **Python 3.12** or newer ("Windows installer (64-bit)").
3. Run the installer. **Important:** on the first screen, tick
   **"Add python.exe to PATH"**, then click **Install Now**.
4. To check: open the Start menu, type `cmd`, press Enter. In the black window, type:
   ```
   python --version
   ```
   You should see something like `Python 3.12.10`. If Windows opens the Microsoft Store instead,
   the "Add to PATH" box was not ticked: run the installer again, choose **Modify**, and tick
   "Add Python to environment variables".

### Step 2: download the code

1. On the project's GitHub page, click the green **Code** button, then **Download ZIP**.
2. Right-click the downloaded ZIP file, then **Extract All…**. Pick a **short** path, for
   example `C:\PrismTool` (very long paths can make the build fail).
3. Check the folders. **This is the most common cause of a failed build**: the files must stay
   exactly where they are in the ZIP. Do not move `build_exe.bat` or any `.py` file.

   ✅ **Correct**: the two folders `prism-export` and `prism-discovery` are **side by side**, and
   `build_exe.bat` is **inside** `prism-export`:

   ```
   C:\PrismTool\nutanix-prism-central-export-main\     ← folder created by "Extract All"
   ├── prism-discovery\
   │   ├── prism_discovery.py
   │   └── requirements.txt
   └── prism-export\
       ├── build_exe.bat           ← double-click this one
       ├── prism_tool.py
       ├── prism_gui.py
       ├── pc_export.py
       ├── pc_stats.py
       └── requirements.txt
   ```
   (The ZIP also holds `docs`, `README.md`, etc. They are not needed for the build.)

   ❌ **Wrong**, the build fails:
   - `build_exe.bat` copied to `C:\PrismTool\` directly, or next to the `prism-export` folder
     instead of inside it;
   - the `.py` files of `prism-export` copied loose into another folder;
   - only `prism-export` copied, without `prism-discovery` next to it.

   Why: `build_exe.bat` first moves into its own folder, then reads `requirements.txt` there and
   looks for the discovery script one level up, in `..\prism-discovery`.

### Step 3: build the executable

1. Open the `prism-export` folder.
2. Double-click **`build_exe.bat`**.
3. A black window opens and shows a lot of text for 2 to 5 minutes (the PC needs Internet access
   to download the libraries; PySide6, the window library, is a large download).
4. At the end you read `OK: dist\PrismTool.exe`.
5. The executable is in `prism-export\dist\PrismTool.exe` (about 60 to 80 MB, because it
   carries Python and the window library). Copy it wherever you like.

> **After updating the code**, delete the `build`, `dist` **and `.venv`** folders inside
> `prism-export` before running `build_exe.bat` again, so the build starts clean and installs
> any new library (for example PySide6 when you update from version 1.0).

### What `build_exe.bat` does, line by line

A `.bat` ("batch") file is a list of Windows commands run one after the other, as if you typed
them in the `cmd` window.

```bat
@echo off
```
Do not print each command before running it (keeps the output readable).

```bat
REM Build PrismTool.exe on Windows ...
```
`REM` means "remark": these lines are comments, ignored by Windows.

```bat
cd /d "%~dp0"
```
Move into the folder that holds the `.bat` file (`%~dp0` means "this script's folder"), so the
script works even when started from somewhere else.

```bat
python -m venv .venv || goto :err
```
Create a **virtual environment** in the `.venv` folder: a private copy of Python for this project,
so nothing gets installed into your PC's main Python. `|| goto :err` means "if this fails, jump to
the `:err` line" (the error message at the end).

```bat
call .venv\Scripts\activate.bat
```
Switch to that virtual environment: the `python` and `pip` commands that follow now use the
private copy.

```bat
python -m pip install --upgrade pip
```
Update `pip`, the tool that downloads and installs Python libraries.

```bat
pip install -r requirements.txt -r ..\prism-discovery\requirements.txt pyinstaller || goto :err
```
Install the libraries listed in both `requirements.txt` files:
- `requests`: sends HTTP requests to Prism Central;
- `openpyxl`: writes Excel files;
- `PyYAML`: reads the API descriptions downloaded by the discovery step;
- `PySide6`: draws the window (buttons, check boxes, log). It is the Python version of **Qt**,
  a widely used toolkit for desktop windows;

plus **PyInstaller**, which turns Python scripts into a single `.exe`.

```bat
pyinstaller --noconfirm --onefile --windowed --name PrismTool ^
  --paths ..\prism-discovery --hidden-import prism_discovery --hidden-import pc_stats --hidden-import prism_gui --hidden-import yaml ^
  prism_tool.py || goto :err
```
Build the executable. A `^` at the end of a line means "the command goes on on the next line".
The options:
- `--noconfirm`: overwrite an older build without asking;
- `--onefile`: make **one single** `.exe` that contains Python and every library;
- `--windowed`: the tool opens its own window, with no black text window behind it;
- `--name PrismTool`: name of the file produced;
- `--paths ..\prism-discovery`: where to find the discovery script, which lives in the other folder;
- `--hidden-import ...`: force PyInstaller to include modules it would not detect on its own;
- `prism_tool.py`: the starting script (it opens the window, or runs a command-line option).

```bat
echo OK: dist\PrismTool.exe
goto :eof
:err
echo Build failed.
exit /b 1
```
Print the result. `goto :eof` ends the script when everything worked; otherwise the lines after
`:err` print "Build failed." and return an error code.

`build_exe.sh` does exactly the same on Linux and macOS. It makes `dist/PrismTool`, which does not
run on Windows: a Windows `.exe` must be built on Windows.

---

## Method B: let GitHub build the executable

The file `.github/workflows/build-windows.yml` describes an automatic build ("GitHub Actions") on
a Windows machine lent by GitHub.

1. Sign in to GitHub and click **Fork** (top right of the project page) to get your own copy.
2. In your copy, open the **Actions** tab and accept enabling workflows if GitHub asks.
3. Click **Build Windows exe** on the left, then **Run workflow**.
4. After 2 to 4 minutes, click the finished run (green tick). At the bottom of the page, under
   **Artifacts**, download **PrismTool-windows**: a ZIP that contains `PrismTool.exe`.

**Publishing a new version.** When a version tag whose name starts with `v` (e.g. `v1.1.0`) is
created, the same workflow also publishes a **GitHub Release** with `PrismTool.exe` and its
SHA-256 checksum attached (release text: `.github/release-notes.md`). Two ways to do it:
- on the GitHub website: **Releases** → **Draft a new release** → *Choose a tag*, type `v1.1.0`,
  *Create new tag* → **Publish release**. A few minutes later `PrismTool.exe` appears under *Assets*;
- or with Git: `git tag v1.1.0` then `git push origin v1.1.0`;
- or simply change the `VERSION` file at the root of the repository to `1.1.0` and commit it to
  `main`: the workflow sees that no release `v1.1.0` exists yet and creates it (with the tag).

### What `build-windows.yml` does

```yaml
on:
  workflow_dispatch:      # manual start with the "Run workflow" button
  push:
    branches: [main]      # automatically on every change to the main branch
    tags: ["v*"]          # and on every version tag (v1.0.0…), which also publishes a Release
                          # (a new number in the VERSION file on main publishes one too)
jobs:
  build:
    runs-on: windows-latest          # on a recent Windows machine provided by GitHub
    steps:
      - uses: actions/checkout@v4    # 1. get the repository's code
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"     # 2. install Python 3.12
      - name: Build                  # 3. same pip + pyinstaller commands as build_exe.bat
        working-directory: prism-export
        run: ...
      - uses: actions/upload-artifact@v4   # 4. offer PrismTool.exe for download
      - name: Publish release              # 5. on a version tag only: compute the SHA-256 and
                                           #    create the GitHub Release with the .exe attached
```

---

## Running the scripts without building the executable

If Python is installed you can also run the scripts directly, from a `cmd` window opened in the
`prism-export` folder:

```
python -m pip install -r requirements.txt -r ..\prism-discovery\requirements.txt
python prism_tool.py
```
This opens the same window as the `.exe`.

Next: [02 – Usage](02-usage.md).
