# Nutanix Prism Central → Excel

A small Windows tool that connects to **Nutanix Prism Central** through its REST API, lists which
APIs are available, and exports your inventory (VMs, clusters, hosts, networks, images, users…)
and the CPU/RAM usage of clusters, hosts and VMs to **Excel** workbooks.

It is written in Python and ships as a **single `.exe`**: build it once, copy it to any Windows PC,
double-click it. No Python needed to run it.

> 🇫🇷 **Résumé en français** : voir [plus bas](#résumé-en-français).

---

## What you get

| You want to… | The tool produces |
|---|---|
| Know which APIs your Prism Central offers | A table on screen + a `prism_discovery.json` file |
| Get the full inventory (VMs, clusters, hosts, subnets, images, users…) | An Excel workbook with one sheet per object type + a **Summary** sheet |
| See CPU and RAM usage (clusters, hosts, VMs) | An Excel workbook with a **Snapshot** sheet and a **History** sheet (up to 1 year) |

The tool is **read-only**: it never changes anything on Prism Central.
The password is asked at every start and is **never saved**.

> The tool's menu and the CPU/RAM workbook are in French (e.g. *Instantané* = Snapshot,
> *Historique* = History). Translations are given in the docs.

## Quick start (no Python knowledge needed)

1. Download `PrismTool.exe` from the
   [**Releases** page](https://github.com/TheBUse91/nutanix-prism-central-export/releases/latest)
   (under *Assets*). Prefer to build it yourself? See [docs/01-installation.md](docs/01-installation.md).
2. Double-click `PrismTool.exe`.
3. Answer the questions: Prism Central address, user name, password.
4. Pick a menu option:
   ```
   1. Lister les API disponibles            → list available APIs
   2. Exporter les données vers Excel        → export everything to Excel
   3. Exporter certaines entités seulement   → export only some objects (e.g. vms,hosts)
   4. Exporter la consommation CPU/RAM       → export CPU/RAM usage
   5. Quitter                                → quit
   ```
5. The Excel file appears in the folder you started the tool from (usually next to the `.exe`).

## Requirements

- **Prism Central** pc.2024.3 or newer (v4 APIs). Older versions work for the inventory with
  the `--api v3` option.
- A **Prism Central account**. A read-only account (role *Prism Viewer*) is enough.
- A **Windows PC** that can reach Prism Central on port **9440**.
- Only to build the executable yourself: **Python 3.9 or newer** (free; see the installation guide).

## Documentation

Written for people who have never used Python or a batch file.

| Document | What's inside |
|---|---|
| [01 – Installation](docs/01-installation.md) | Install Python, download the code, build `PrismTool.exe`, every line explained |
| [02 – Usage](docs/02-usage.md) | The menu, the command line, every option, the files produced |
| [03 – Key concepts](docs/03-concepts.md) | REST APIs, JSON, paging, v3 vs v4 APIs, certificates: what you need to read the code |
| [04 – The code explained](docs/04-code-explained.md) | Every file and every function, in plain words |
| [05 – Troubleshooting & FAQ](docs/05-troubleshooting.md) | Common error messages and how to fix them |
| [06 – Glossary](docs/06-glossary.md) | Every technical term used |

## Repository layout

```
.
├── README.md                     ← this file
├── LICENSE                       ← MIT license
├── VERSION                       ← version number; changing it publishes a new release
├── docs/                         ← documentation
├── .github/workflows/
│   └── build-windows.yml         ← builds PrismTool.exe automatically on GitHub
├── prism-export/
│   ├── prism_tool.py             ← entry point: the interactive menu
│   ├── pc_export.py              ← inventory export to Excel
│   ├── pc_stats.py               ← CPU / RAM usage export to Excel
│   ├── requirements.txt          ← Python libraries needed
│   ├── build_exe.bat             ← builds PrismTool.exe on Windows
│   └── build_exe.sh              ← same for Linux / macOS
└── prism-discovery/
    ├── prism_discovery.py        ← discovers which APIs are available
    └── requirements.txt
```

## Security

- The password is typed at start (hidden) or read from an environment variable. It is never
  written to disk or into the output files.
- The Excel and JSON files the tool produces describe **your** infrastructure (names, IP
  addresses…). Do not publish them. The `.gitignore` file keeps them out of Git.
- `--insecure` (or answering "yes" to the certificate question in the menu) turns off
  certificate checking. Use it only on a network you trust.

## License

MIT, see [LICENSE](LICENSE). Unofficial project, not affiliated with Nutanix.
"Nutanix" and "Prism" are trademarks of Nutanix, Inc.

---

## Résumé en français

**PrismTool** se connecte à **Nutanix Prism Central** par son API REST et produit des fichiers
**Excel** :

- **Découverte** : la liste des API disponibles sur votre Prism Central (tableau + fichier JSON) ;
- **Inventaire** : un onglet par type d'objet (VM, clusters, hôtes, réseaux, images,
  utilisateurs…) et un onglet *Summary* ;
- **Consommation CPU / RAM** des clusters, hôtes et VM : un onglet *Instantané* (valeur actuelle)
  et un onglet *Historique* (moyenne et pic par jour, jusqu'à un an).

L'outil est en **lecture seule** et ne modifie rien. Le mot de passe est demandé à chaque
lancement et n'est jamais enregistré. Le menu de l'outil est en français.

**Démarrage rapide** : téléchargez `PrismTool.exe` sur la
[page **Releases**](https://github.com/TheBUse91/nutanix-prism-central-export/releases/latest)
et double-cliquez dessus. Pour le construire vous-même : installez Python (en cochant « Add python.exe to PATH »), téléchargez le
code (bouton vert **Code** puis **Download ZIP**), double-cliquez sur
`prism-export\build_exe.bat`, puis lancez `prism-export\dist\PrismTool.exe`. Le détail pas à pas
est dans [docs/01-installation.md](docs/01-installation.md) (en anglais).

Licence MIT. Projet non officiel, sans lien avec Nutanix.
