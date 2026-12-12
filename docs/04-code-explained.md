# 04 – The code explained

This page walks through every file and every function. Read [03 – Key concepts](03-concepts.md)
first if words like *endpoint*, *JSON* or *paging* are new to you.

## Overview

```
                 ┌──────────────────────┐
  double-click → │  prism_tool.py       │  menu, asks host / user / password once
                 └──────────┬───────────┘
          ┌─────────────────┼──────────────────────┐
          ▼                 ▼                      ▼
 prism_discovery.py    pc_export.py            pc_stats.py
 "which APIs exist?"   inventory → Excel       CPU/RAM → Excel
                            ▲                      │
                            └──── reuses ──────────┘
                     (PrismClient, fetch_v4, write_sheet…)
```

- **`prism_tool.py`** only asks questions and calls the three other scripts.
- **`pc_export.py`** holds the shared building blocks (HTTP client, paging, Excel writing).
  **`pc_stats.py`** imports them.
- **`prism_discovery.py`** is independent (it has its own small HTTP client) and only writes JSON.

Each of the three working scripts has a `main(argv)` function. `argv` is the list of options,
like `["--host", "pc.example.local", "--insecure"]`. That is how the menu calls them, and how
they can be run on their own from the command line.

---

## `prism-export/prism_tool.py` – the menu

| Part | What it does |
|---|---|
| Top of file | Adds the `prism-discovery` folder to Python's search path (`sys.path`), so `import prism_discovery` works during development. In the `.exe`, PyInstaller has already bundled it. |
| `FROZEN`, `APP_DIR` | `FROZEN` is true when running as the `.exe`. `APP_DIR` is the folder of the `.exe` (or of the script): downloaded API descriptions are cached in `APP_DIR\specs`. |
| `DISCOVERY_ERRORS` | Turns the discovery exit codes 2, 3, 4 into French messages. |
| `_ask(prompt, default)` | Asks a question; Enter alone returns the default. |
| `_yes(prompt, default)` | Asks a yes/no question; accepts `o`, `oui`, `y`, `yes`. |
| `interactive()` | Asks host, port, user, password and the certificate question **once**. Puts the password in the environment variables `PC_PASSWORD` and `PRISM_PASSWORD` (only for this running program, never on disk, never on a command line). Then loops on the menu and calls `prism_discovery.main`, `pc_export.main` or `pc_stats.main` with the right options. A `SystemExit` raised by a script (fatal error) is caught so the menu stays open. |
| `main()` | No options → `interactive()`. Otherwise the first word picks the tool: `discover`, `export` or `stats`, and the rest is passed on. |
| `if __name__ == "__main__":` | Runs `main()`, turns Ctrl+C and unexpected errors into readable messages and, for the `.exe` started by double-click, waits for Enter so the window does not close before you can read it. |

---

## `prism-export/pc_export.py` – inventory to Excel

### The API catalogue: `V3_APIS` and `V4_APIS`

Two Python dictionaries at the top of the file. Each entry = one Excel sheet:

```python
"VMs": {
    "path": "vmm/{v}/ahv/config/vms",      # v4 endpoint; {v} is replaced by v4.0, v4.1…
    "columns": [
        ("Name", "name"),                  # (column title, dotted path in the JSON)
        ("Cluster", "cluster.extId"),
        ...
    ],
},
```

- v3 entries have `"endpoint"` (e.g. `vms`) and `"kind"` (e.g. `vm`) instead of `"path"`.
- `"columns"` is optional. Without it (or with `--raw`) **every** field becomes a column.
- A path may end with `|unique` to remove duplicates from a list (e.g. hypervisor types of a cluster).
- A column whose title ends with *count* and that points to a list shows the list's **length**.

**To add a sheet or a column, you only edit these dictionaries.** No other code changes needed.

### `class PrismClient` – talking to Prism Central

| Method | What it does |
|---|---|
| `__init__(host, port, user, password, verify, timeout)` | Prepares a `requests.Session` (keeps the connection open between calls) with Basic authentication and JSON headers. Base address: `https://<host>:<port>/api`. `verify` is `True`, `False` (`--insecure`) or a certificate file (`--ca-bundle`). |
| `request(method, path, retries=4, ...)` | Sends one request. On a network error, waits 2 s, 4 s, 8 s… and retries. On HTTP 429/502/503/504 (busy), waits (using the `Retry-After` header if given) and retries. On a certificate error, stops with an explanation. |
| `check_login()` | Calls `nutanix/v3/users/me`. 401 → stops with "Login failed". Other errors (except 404) → stops with the details. |

Detail: `verify` is passed on **every** request instead of once on the session, because `requests`
ignores the session setting when the environment variable `REQUESTS_CA_BUNDLE` is set.

### Errors: `ApiUnavailable` and `_raise_for`

`ApiUnavailable` is a custom error meaning "this API can't be used here". `_raise_for(response)`
raises it for 404/405/501 (*not available*), 403 (*forbidden for this user*) and any other code
≥ 400. The main loop catches it, writes the reason on the Summary sheet and moves on to the next API.

### Fetching all pages

| Function | What it does |
|---|---|
| `fetch_v3(c, d, page_size, limit, progress)` | Loop: `POST /api/nutanix/v3/<endpoint>/list` with body `{"kind", "length", "offset"}`. Adds the `entities` to the result, moves `offset` forward. Stops when a page is empty, when `metadata.total_matches` is reached, or at `limit` (`--max`). Calls `progress(done, total)` to update the counter on screen. |
| `fetch_v4(c, d, version, page_size, limit, progress)` | Loop: `GET /api/<path>?$page=N&$limit=100`. On the **first** page, a 404 makes it try the next version (`v4.0` → `v4.1` → `v4.2`). Remembers the version that worked in `d["_resolved"]`. Reads `data` (turned into a list if it is a single object) and `metadata.totalAvailableResults`. Stops on a short page, the total, or `limit`. |

### Turning JSON into rows

| Function | What it does |
|---|---|
| `get_path(obj, "a.b[].c")` | Follows a dotted path in the JSON. `[]` goes through every item of a list and collects the values. Missing key → `None` (empty cell). |
| `_summarise_item(x)` | Shows an object inside a list as short text: its `name`, `display_name`, `value`, `ip`, `extId` or `uuid`, whichever comes first. |
| `to_cell(v)` | Makes any value fit in one Excel cell: numbers stay numbers; a list of simple values becomes `a, b, c`; a list of objects becomes their short names; a simple map like categories becomes `Environment=Prod; Owner=IT`; anything else becomes compact JSON text. |
| `flatten(obj)` | For `--raw` or sheets without chosen columns: walks every nested object and makes one key per leaf, e.g. `spec.resources.memory_size_mib`. Stops at depth 6. Category maps stay in one cell. |
| `rows_for(entities, columns, raw)` | Builds the header row and data rows. With chosen columns: one `get_path` per column. Without: `flatten` every object, gather every key seen, put `name` / `uuid` / `extId` first. |
| `readable(key)` | Makes a column title from a key: `spec.resources.memory_size_mib` → `Spec > Memory size mib`, `powerState` → `Power state`. |

### Writing Excel (with `openpyxl`)

| Function | What it does |
|---|---|
| `clean(v)` | Removes control characters Excel refuses, and cuts text longer than 32,000 characters (Excel's cell limit is 32,767). |
| `write_sheet(wb, title, headers, rows)` | Creates a sheet, writes the rows, styles the header (white bold on dark blue), freezes the first row and column, adds filters, and sizes columns from the first 200 rows (max width 60). |
| `safe_title(wb, title)` | Excel sheet names: max 31 characters, no `[ ] : * ? / \`, and unique (adds ` (2)`, ` (3)`… if needed). |

### `parse_args`, `select`, `main`

- `parse_args(argv)` declares every command-line option with `argparse`, which also produces the
  `--help` text.
- `select(apis, only)` keeps only the sheets named in `--only`. A sheet matches by its name
  (`VMs`), its name with `_` instead of spaces, its v3 endpoint or kind, or the last part of its
  v4 path. Nothing matched → stops and lists the known names.
- `main(argv)`:
  1. reads options; asks host, user, password if missing (or takes them from `PC_USER` / `PC_PASSWORD`);
  2. builds a `PrismClient` and calls `check_login()`;
  3. picks `V4_APIS` or `V3_APIS`, filtered by `--only`;
  4. with `--list`: fetches **one** object from each API and prints *available* or the reason, then stops;
  5. otherwise, for each API: fetch all pages → rows → one sheet (and a JSON file with `--json`).
     `ApiUnavailable` → *skipped*; any other error → *error*; the loop always goes on;
  6. fills the **Summary** sheet (host, user, date, API family, then one line per API) and saves.

---

## `prism-export/pc_stats.py` – CPU and RAM usage

### Constants

- `CPU_PCT`, `CPU_USED_HZ`, `MEM_PCT`… : the **names of the metrics** in the Nutanix answers, for
  clusters/hosts and for VMs (`VM_…`). Each is a list of candidates; the **first one that has data
  wins** (e.g. RAM % tries `aggregateHypervisorMemoryUsagePpm`, then `overallMemoryUsagePpm`).
- `VM_SELECT`: the list of VM metrics to ask for (`$select`), so the answer stays small.
- `SNAP_HEADERS`, `HIST_HEADERS`: column titles of the *Instantané* and *Historique* sheets.

### Helper functions

| Function | What it does |
|---|---|
| `iso(t)` | Date → text in the ISO-8601 UTC format the API expects: `2026-01-31T00:00:00Z`. |
| `parse_ts(s)` | Text timestamp from the API → Python date in **local time** (what Excel should show). Trims 9-digit fractions of a second that older Python versions refuse. |
| `series(stats, names)` | From an answer, takes the first metric in `names` that has points and returns `{time: value}`. |
| `tuples_to_metrics(tuples)` | VM answers come "one point per time, all metrics in it". This turns them around into "one list of points per metric", the same shape as clusters and hosts. |
| `last(s)` | Most recent `(time, value)` of a series. |
| `scale(v, div)` | Divides and rounds to 2 decimals (ppm→%, Hz→GHz, bytes→GiB); keeps empty as empty. |
| `bucket(t, interval)` | Groups points: by **day** for a daily step, by minute otherwise. |

### `class Stats` – statistics calls

| Method | What it does |
|---|---|
| `get(ns, path, params, what)` | `GET /api/<ns>/<version>/<path>`, trying each version until one is not 404, then **remembers** the working version for that namespace. Errors are recorded in `self.calls` (shown on the Résumé sheet). |
| `window(start, end, interval, stat)` | Builds the query parameters `$startTime`, `$endTime`, `$samplingInterval`, `$statType`. |
| `cluster(ext, params, what)` | `clustermgmt/.../stats/clusters/{extId}`. |
| `host(cluster_ext, ext, params, what)` | `clustermgmt/.../stats/clusters/{clusterExtId}/hosts/{extId}`. |
| `vms(vm_ids, params, what)` | Tries the fast way first: `vmm/.../ahv/stats/vms`, all VMs, 100 per page, with `$select`. If Prism Central refuses `$select` (HTTP 400), tries again without it. If the list call fails, **falls back** to one call per VM (`.../stats/vms/{extId}`), with a counter on screen. |

### `inventory(c, versions, levels)`

Uses `fetch_v4` from `pc_export.py` to list clusters, hosts and VMs (only the levels asked for).
The Prism Central "cluster" itself is removed from the cluster list (it has no useful usage figures).

### `main(argv)`

1. Reads options, checks `--levels`, asks for what is missing, logs in (same as the export).
2. Gets the inventory and builds lookup tables `extId → name` for clusters and hosts.
3. Prepares three time windows:
   - **snapshot**: the last hour, 5-minute step, average;
   - **history average** and **history max**: from `--days` ago to now, step `--interval`.
     With a daily step, the start is moved to midnight so each row is a whole day.
4. `three(fn, label)` runs one statistics call for each of the three windows; a failure gives an
   empty result instead of stopping everything.
5. `add(level, cluster, host, name, snap, avg, max, …)` turns the three answers into rows:
   - one *Instantané* row with the latest values;
   - *Historique* rows: average and max series are merged by day (or hour), one row each.
   - For VMs, RAM in GiB is computed from RAM % × configured memory when the API gives only a
     percentage. vCPU = sockets × cores per socket.
6. Loops over clusters, then hosts (skipping hosts of unknown clusters), then VMs (sorted by
   cluster and name).
7. Writes the workbook: *Résumé* (parameters, API versions, every call), *Instantané*,
   *Historique*. Past 1,000,000 rows the history is split into *Historique (2)*, *(3)*…
   Dates get a `dd/mm/yyyy` format. With `--json`, the raw answers are saved too.

---

## `prism-discovery/prism_discovery.py` – which APIs exist?

### Catalogues and settings

- `V3_CATALOG`: list of `(endpoint, kind, confidence)` for about 30 v3 object types.
- `V4_CATALOG`: list of `(namespace, path, label, confidence)` for about 30 v4 endpoints.
- *confidence* is `high`, `medium` or `guess`: how sure the author was that the path is right
  (the list was built from public documentation). A real run tells you which ones exist.
- `DEFAULT_SPEC_BASE`, `DEFAULT_NAMESPACES`, `DEFAULT_SPEC_VERSIONS`: where and what to download
  for the **online** mode (below).

### Data classes

- `EndpointResult`: one line of the result (API, namespace, entity, method, path, status, HTTP
  code, total count, version, response time, note…).
- `DiscoveryReport`: the whole JSON file (host, start time, user name, results, download log).
  It never contains the password.

### Functions

| Function | What it does |
|---|---|
| `PrismClient` | A small HTTP client like the one in `pc_export.py`, which also measures response time. |
| `classify(code)` | HTTP code → `available` (2xx), `forbidden` (401/403), `not_found` (404) or `error`. |
| `short_error(r)` | Extracts a short readable error message from a v3 or v4 error answer. |
| `check_auth(c)` | Calls `users/me`. Returns `None` on 401 (wrong password). |
| `probe_v3(c, path, kind, confidence)` | `POST .../v3/<path>/list` asking for 1 object; reads the total count. |
| `probe_v4(c, ns, path, ...)` | `GET /api/<ns>/<version>/<path>` for each version in turn, until one is not 404. |
| `_get_with_limit(c, url)` | GET with `$limit=1`; if refused (400), GET without it. |
| `_fill_from_response(res, r, ms)` | Fills status, HTTP code, time and total from an answer. |
| `fetch_spec(ns, ver, ...)` | Downloads the official **OpenAPI** description (YAML) of one v4 namespace and version from developers.nutanix.com, or reads it from the `specs` cache folder. If the site cannot be reached once, it stops trying for the rest of the run. |
| `list_get_endpoints(spec)` | From that description, keeps every GET endpoint whose path has no `{id}`, i.e. the "list" endpoints. |
| `discover_online(...)` | For each namespace, tries versions newest first (v4.2, v4.1, v4.0): reads the spec, tests every list endpoint on your Prism Central, and keeps the newest version your Prism Central answers on. |
| `print_table(results)` | Prints the aligned table and a count per status. |
| `parse_args`, `main(argv)` | Options; login check (returns 2/3/4 on wrong password / certificate / unreachable); v3 probes; v4 online discovery, or the built-in `V4_CATALOG` if no spec could be read; prints and saves the JSON. Returns 0 on success. |

---

## How to change things

| I want to… | Where |
|---|---|
| Add a column to the VM sheet | `pc_export.py`, `V4_APIS["VMs"]["columns"]`: add `("My title", "dotted.path")`. Run once with `--raw --only vms` to see every available path. |
| Export a new object type | Add an entry to `V4_APIS` (and/or `V3_APIS`) with its `path`. |
| Change the menu text or defaults | `prism_tool.py`, function `interactive()`. |
| Add a CPU/RAM metric | `pc_stats.py`: the constants at the top, `SNAP_HEADERS` / `HIST_HEADERS`, and the `add()` function. |
| Rebuild the `.exe` after a change | Delete `build` and `dist`, run `build_exe.bat` again. |

Next: [05 – Troubleshooting](05-troubleshooting.md).
