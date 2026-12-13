# Prism Central → Excel exporter (v1)

> Beginner-friendly documentation for the whole project is in [../docs](../docs/) and the [main README](../README.md).

One Python script that logs in to Nutanix Prism Central, checks which list APIs
are available, pulls every entity page by page and writes one sheet per entity
type to an `.xlsx` workbook, with a **Summary** sheet showing every API tried,
its status (exported / skipped / error) and its row count.

## Setup
```
pip install -r requirements.txt
```
Python 3.9+.

## Use
```
# Show which APIs this Prism Central offers (no export)
python pc_export.py --host pc.example.local --list

# Export everything available (prompts for user and password)
python pc_export.py --host pc.example.local

# Self-signed certificate on a trusted network
python pc_export.py --host 192.0.2.10 --insecure
#   ...or verify against your CA:  --ca-bundle ca.pem

# A subset, every field instead of curated columns, plus raw JSON
python pc_export.py --host pc.example.local --only vms,hosts,clusters --raw --json

# Older Prism Central (before pc.2024.3): use the v3 APIs
python pc_export.py --host pc.example.local --api v3
```
Credentials: typed at runtime (password hidden). For scheduled runs you can set
`PC_USER` and `PC_PASSWORD` environment variables instead.

| Option | Meaning |
|---|---|
| `--api v3/v4` | API family. v4 is default (PC pc.2024.3 / 7.x+); use v3 for older PCs. |
| `--v4-version` | v4 namespace version, default `v4.0`. |
| `--list` | Discovery only. |
| `--only` | Comma list of sheets/endpoints, e.g. `vms,subnets`. |
| `--raw` | All fields flattened into columns (`Spec > Name`, `Status > Power state`…). |
| `--json` | Also save raw JSON per API in `<output>_json/`. |
| `--max N` | Stop after N entities per API (quick test). |
| `--page-size` | Default 500 (v3) / 100 (v4), which are the API maximums. |
| `--out` | Output file. Default `prism_export_<host>_<timestamp>.xlsx`. |

## What gets exported
v3: VMs, Clusters, Hosts, Subnets, Images, Projects, Categories, Users, User
groups, Roles (curated columns) plus Access policies, Security policies, VPCs,
Floating IPs, Protection rules, Recovery plans, Availability zones, Volume
groups, Directory services, Blueprints, Apps (all fields).

v4: VMs, Clusters, Hosts, Subnets (curated) plus VPCs, Floating IPs, Storage
containers, Images, Templates, Volume groups, Categories, Users, User groups,
Roles, Auth policies, Directory services, Security policies, Protection
policies, Recovery points, Alerts, Licenses.

APIs that return 404 or 403 are skipped and listed on the Summary sheet, so the
same script works across PC versions and with read-only accounts.

## Notes
- A read-only account (e.g. *Prism Viewer*) is enough.
- In v3 the Clusters list also includes the Prism Central instance itself.
- Curated column paths live in `V3_APIS` / `V4_APIS` at the top of the script;
  add or rename columns there.

## Executable (discovery + export in one tool)
`prism_tool.py` is the single entry point. Run without arguments (or double-click
the executable) to open the **window** (same look as PrismViz, `prism_gui.py`, PySide6):
a connection dialog (address, port, user, password, self-signed certificate), then a dark
window with one button per action (🔎 Lister les API, ⬇ Export Excel complet,
☑ Export de certaines entités, 📈 Consommation CPU / RAM), the options of that action,
**▶ Lancer**, a log, and buttons to open the produced file or its folder. Files go to
`Documents\PrismTool` by default (changeable). Screenshots: `../docs/images/`.
`PrismTool console` opens the former text menu. Command line also works:
`PrismTool discover ...` / `PrismTool export ...` / `PrismTool stats ...`.

Build (PyInstaller, one file, must be built on the target OS):
- Windows: `build_exe.bat` → `dist\PrismTool.exe`
- Linux/macOS: `./build_exe.sh` → `dist/PrismTool`

Both folders `prism-export/` and `prism-discovery/` must sit side by side when building.

## Consommation CPU / RAM (`pc_stats.py`, button 📈 in the window)
Exporte la consommation CPU et RAM des **clusters, hôtes et VM** dans un classeur :
- **Instantané** : valeur la plus récente (dernière heure, pas de 5 min) par cluster, hôte et VM.
- **Historique** : une ligne par jour (par défaut) et par élément sur 365 jours, avec la moyenne
  et le pic (max) du jour. Colonne *Niveau* (Cluster / Hôte / VM) à filtrer, prête pour un
  tableau croisé dynamique.
- **Résumé** : paramètres, versions d'API utilisées, appels en erreur.

Colonnes : CPU % et GHz (utilisé, capacité), vCPU des VM, RAM % et Go (utilisée, capacité).
```
PrismTool stats --host pc.example.local --user admin --insecure                 # 365 jours, pas journalier
PrismTool stats --host pc.example.local --insecure --days 30 --interval 3600    # 30 jours, pas horaire
PrismTool stats --host pc.example.local --insecure --levels cluster,host --no-history
```
API v4 utilisées : `clustermgmt/<v>/stats/clusters/{id}`, `clustermgmt/<v>/stats/clusters/{c}/hosts/{id}`,
`vmm/<v>/ahv/stats/vms` (repli : un appel par VM). Métriques : `hypervisorCpuUsagePpm`, `cpuUsageHz`,
`cpuCapacityHz`, `aggregateHypervisorMemoryUsagePpm` (ou `overallMemoryUsagePpm`),
`overallMemoryUsageBytes`, `memoryCapacityBytes` ; VM : `hypervisorCpuUsagePpm`, `memoryUsagePpm`,
`memoryUsageBytes`. Les ppm sont convertis en % (÷ 10 000). L'historique disponible dépend de la
rétention des statistiques de Prism Central : les jours sans donnée n'apparaissent pas.
Au pas horaire sur un an avec beaucoup de VM, l'historique est découpé en plusieurs onglets
(limite Excel d'un million de lignes).
