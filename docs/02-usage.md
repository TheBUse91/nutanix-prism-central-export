# 02 – Usage

## 1. The interactive menu (easiest)

Double-click `PrismTool.exe` (or run `python prism_tool.py`). The tool asks, in French:

| Question (French) | Meaning | Default |
|---|---|---|
| Adresse de Prism Central (FQDN ou IP) | Prism Central name or IP address, e.g. `pc.example.local` | – |
| Port | Network port of Prism Central | `9440` |
| Utilisateur | User name | `admin` |
| Mot de passe pour … | Password (nothing shows while you type, that is normal) | – |
| Ignorer la vérification du certificat ? (O/n) | Skip the certificate check? Answer `o` (yes) if Prism Central uses its default self-signed certificate | yes |

Press **Enter** to accept the default shown in `[brackets]`. Then the menu:

| Choice | What it does |
|---|---|
| **1** Lister les API disponibles | Discovery: tests every known API and saves `prism_discovery.json` |
| **2** Exporter les données vers Excel | Exports every available object type to one workbook |
| **3** Exporter certaines entités seulement | Same, for a list you type, e.g. `vms,clusters,hosts,subnets` |
| **4** Exporter la consommation CPU/RAM | Asks: number of days of history (`365`), step day `j` or hour `h`, levels (`cluster,host,vm`) |
| **5** Quitter | Quit |

After each export the menu comes back, so you can run several exports with one login.
If something fails, the error is shown and the menu stays open.

## 2. The command line (for scripts and scheduled tasks)

Open `cmd` in the folder of `PrismTool.exe` and type one of:

```
PrismTool discover --host pc.example.local -u admin --insecure
PrismTool export   --host pc.example.local --user admin --insecure
PrismTool export   --host pc.example.local --user admin --insecure --only vms,hosts
PrismTool stats    --host pc.example.local --user admin --insecure --days 365
```

With Python instead of the `.exe`: `python prism_tool.py export ...`, or call a script directly:
`python pc_export.py ...`, `python pc_stats.py ...`, `python ..\prism-discovery\prism_discovery.py ...`.

**No password on the command line.** It is asked (hidden), or read from an environment variable,
which is handy for scheduled tasks:

```
set PC_USER=readonly-user
set PC_PASSWORD=...           (export and stats)
set PRISM_PASSWORD=...        (discover)
PrismTool export --host pc.example.local --insecure
```

## 3. Options

### `export` (inventory, `pc_export.py`)

| Option | Meaning | Default |
|---|---|---|
| `--host` | Prism Central name or IP | asked |
| `--port` | Port | `9440` |
| `--user` | User name (or env `PC_USER`) | asked |
| `--api v3` / `--api v4` | Which API family. v4 for Prism Central pc.2024.3 and newer, v3 for older ones | `v4` |
| `--v4-version` | v4 versions to try, in order | `v4.0,v4.1,v4.2` |
| `--list` | Only show which APIs answer, export nothing | off |
| `--only` | Comma list of sheets to export, e.g. `vms,subnets` | all |
| `--raw` | Every field as its own column, instead of the chosen columns | off |
| `--json` | Also save the raw answers as JSON files, in `<output>_json\` | off |
| `--max N` | At most N objects per type (quick test) | no limit |
| `--page-size` | Objects per request | 500 (v3), 100 (v4), the API maximums |
| `--out` | Output file name | `prism_export_<host>_<date>_<time>.xlsx` |
| `--insecure` | Do not check the certificate | off |
| `--ca-bundle file.pem` | Check the certificate against this certificate authority file | – |
| `--timeout` | Seconds to wait for each answer | `60` |

**Sheets produced (v4):** VMs, Clusters, Hosts, Subnets (chosen columns), plus VPCs, Floating IPs,
Storage containers, Images, Templates, Volume groups, Categories, Users, User groups, Roles,
Auth policies, Directory services, Security policies, Protection policies, Recovery points,
Alerts, Licenses (all fields). **Summary** lists every API tried, with its status
(*exported*, *skipped*, *error*) and its row count.

**Sheets produced (v3):** VMs, Clusters, Hosts, Subnets, Images, Projects, Categories, Users,
User groups, Roles (chosen columns), plus Access policies, Security policies, VPCs, Floating IPs,
Protection rules, Recovery plans, Availability zones, Volume groups, Directory services,
Blueprints, Apps.

An API that answers 404 (does not exist on your version) or 403 (your account may not read it) is
simply skipped and shown on the Summary sheet.

### `stats` (CPU / RAM usage, `pc_stats.py`)

| Option | Meaning | Default |
|---|---|---|
| `--host`, `--port`, `--user`, `--insecure`, `--ca-bundle` | As above | |
| `--days` | Length of the history, in days | `365` |
| `--interval` | Step of the history in seconds: `86400` = one row per day, `3600` = one per hour | `86400` |
| `--levels` | Which levels: any of `cluster,host,vm` | all three |
| `--no-history` | Only the current values (Snapshot sheet) | off |
| `--v4-version` | v4 versions to try | `v4.0,v4.1,v4.2` |
| `--json` | Also save the raw statistics as JSON | off |
| `--out` | Output file name | `prism_cpu_ram_<host>_<date>_<time>.xlsx` |
| `--timeout` | Seconds to wait for each answer | `120` |

**Sheets produced** (titles and columns are in French):

| Sheet | Meaning | Content |
|---|---|---|
| *Résumé* | Summary | Parameters, API versions used, every call and its status |
| *Instantané* | Snapshot | Most recent value (last hour, 5-minute step) per cluster, host and VM |
| *Historique* | History | One row per day (or hour) and per item: average and peak (max) |

Columns: *Niveau* (level: Cluster / Hôte = host / VM), *Cluster*, *Hôte* (host), *Nom* (name),
*Date* or *Horodatage* (timestamp), *CPU moyen / max (%)* (average / peak CPU),
*CPU utilisé / capacité (GHz)* (used / capacity), *vCPU*, *RAM moyenne / max (%)*,
*RAM utilisée / capacité (Go)* (GiB).

The history only goes back as far as Prism Central keeps statistics: days with no data are
missing. An hourly history over a year with many VMs is split into several sheets, because an
Excel sheet holds at most about one million rows.

### `discover` (API discovery, `prism_discovery.py`)

| Option | Meaning | Default |
|---|---|---|
| `--host` (required), `--port`, `-u` / `--username` | As above | |
| `--password-env` | Name of the env variable holding the password | `PRISM_PASSWORD` |
| `--insecure` / `--ca-bundle` | Certificate check | |
| `--api v3/v4/both` | Which APIs to test | `both` |
| `--source online` / `catalog` | `online`: read the official API list from developers.nutanix.com; `catalog`: use the list built into the script | `online` |
| `--spec-dir` | Folder where downloaded API descriptions are kept | `specs` |
| `--offline` | Use only the descriptions already in `--spec-dir` | off |
| `--namespaces`, `--spec-versions`, `--spec-base`, `--v4-versions` | Advanced: which API groups and versions to read | |
| `-o` / `--output` | JSON output file | `prism_discovery.json` |
| `--timeout` | Seconds per answer | `20` |

Status of each API in the table: **available** (works for this account), **forbidden** (exists
but your account may not use it), **not_found** (not on this version), **error** (anything else,
see the *note*). Exit codes: 0 ok, 2 wrong password, 3 certificate error, 4 Prism Central
unreachable.

Next: [03 – Key concepts](03-concepts.md).
