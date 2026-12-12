# 05 – Troubleshooting & FAQ

## Building the executable

| Problem | Fix |
|---|---|
| `'python' is not recognized…` or the Microsoft Store opens | Python is not installed or not in the PATH. Run the Python installer again, choose **Modify**, tick "Add Python to environment variables". Close and reopen the window. |
| `Build failed.` right after `pip install` | The PC has no Internet access to download libraries, or a proxy blocks it. Try from another network, or use Method B (GitHub) in [01 – Installation](01-installation.md). |
| `No module named prism_discovery` | `prism-export` and `prism-discovery` are not side by side. Extract the ZIP again keeping both folders. |
| The new `.exe` still behaves like the old one | Delete the `build` and `dist` folders in `prism-export`, then run `build_exe.bat` again. |
| Antivirus blocks `PrismTool.exe` | Single-file executables made with PyInstaller are sometimes flagged by mistake. Build it yourself from the source, or ask your security team to allow it. |

## Connecting

| Message | Meaning and fix |
|---|---|
| `TLS error talking to …` / `erreur de certificat TLS` | Prism Central's certificate is not trusted by your PC (usually the default self-signed one). Use `--ca-bundle file.pem`, or `--insecure` on a trusted network (answer `o` to the certificate question in the menu). |
| `Login failed (HTTP 401)` / `identifiants refusés` | Wrong user name or password. Local accounts are typed as `admin`; directory accounts often as `user@domain`. |
| `connection error, retrying…` then a crash / `Prism Central injoignable` | The PC cannot reach Prism Central. Check the address and that port **9440** is open: in PowerShell, `Test-NetConnection pc.example.local -Port 9440`. |
| `HTTP 503, retrying in …` | Prism Central is busy. The tool waits and retries on its own (4 times). |

## Exporting

| Question | Answer |
|---|---|
| Many sheets say *skipped, not available (HTTP 404)* | Normal: that API does not exist on your Prism Central version, or that feature is not enabled. |
| Sheets say *forbidden for this user (HTTP 403)* | Your account may not read that data. Use an account with a wider read-only role. |
| My Prism Central is older than pc.2024.3 | Use `--api v3` for the inventory. CPU/RAM statistics need v4. |
| The Cluster column shows a long code instead of a name | In v4 the VM only carries the cluster's identifier (`extId`). Look it up on the Clusters sheet, or use `--api v3` which gives names. |
| I want every field, not just the chosen columns | Add `--raw`. |
| The history has gaps / starts later than asked | Prism Central keeps statistics for a limited time; the tool can only export what is still there. |
| The stats export is slow | With many VMs and a step of 1 hour over a year, the amount of data is large. Use the daily step (default), fewer days (`--days 90`), or fewer levels (`--levels cluster,host`). If the VM list call is refused, the tool falls back to one call per VM, which is slower. |
| Where is my Excel file? | In the folder you started the tool from (next to `PrismTool.exe` when you double-click it). The name starts with `prism_export_` or `prism_cpu_ram_`. |

## Discovery

| Question | Answer |
|---|---|
| `Cannot download specs from https://developers.nutanix.com…` | The PC cannot reach the Nutanix developer site. The tool falls back to its built-in list. To work offline, copy a `specs` folder from a PC that has access next to the `.exe` and use `--offline`. |
| Many `not_found` lines | Expected: the tool tests many paths; only those your version has will answer. |

## Is it safe?

- The tool only **reads**: GET requests, and POST `…/list` requests that are searches.
- The password is never saved. It lives only in the memory of the running program.
- The files it writes contain your infrastructure details: keep them private.

Next: [06 – Glossary](06-glossary.md).
