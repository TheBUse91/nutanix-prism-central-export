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
2. Right-click the downloaded ZIP file, then **Extract All…**. Pick for example `C:\PrismTool`.
3. You must end up with two folders **side by side**: `prism-export` and `prism-discovery`.
   This matters: the build looks for one from the other.

### Step 3: build the executable

1. Open the `prism-export` folder.
2. Double-click **`build_exe.bat`**.
3. A black window opens and shows a lot of text for 1 to 3 minutes (the PC needs Internet access
   to download the libraries).
4. At the end you read `OK: dist\PrismTool.exe`.
5. The executable is in `prism-export\dist\PrismTool.exe`. Copy it wherever you like.

> **After updating the code**, delete the `build` and `dist` folders inside `prism-export`
> before running `build_exe.bat` again, so the build starts clean.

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

plus **PyInstaller**, which turns Python scripts into a single `.exe`.

```bat
pyinstaller --noconfirm --onefile --console --name PrismTool ^
  --paths ..\prism-discovery --hidden-import prism_discovery --hidden-import pc_stats --hidden-import yaml ^
  prism_tool.py || goto :err
```
Build the executable. A `^` at the end of a line means "the command goes on on the next line".
The options:
- `--noconfirm`: overwrite an older build without asking;
- `--onefile`: make **one single** `.exe` that contains Python and every library;
- `--console`: the tool runs in a text window (it asks questions on the keyboard);
- `--name PrismTool`: name of the file produced;
- `--paths ..\prism-discovery`: where to find the discovery script, which lives in the other folder;
- `--hidden-import ...`: force PyInstaller to include modules it would not detect on its own;
- `prism_tool.py`: the starting script (the menu).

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

Next: [02 – Usage](02-usage.md).
