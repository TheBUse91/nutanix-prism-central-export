#!/usr/bin/env python3
"""
Prism Tool: one entry point (and one executable) for discovery + Excel export.

Double-click the executable (or run without arguments) for the window (same look as
PrismViz): a connection dialog, then one button per action and a log.
`PrismTool console` opens the former text menu in a console.

Command line use is also possible:
  prism_tool discover --host pc.example.local -u admin --insecure
  prism_tool export   --host pc.example.local --user admin --insecure --only vms,hosts
  prism_tool stats    --host pc.example.local --user admin --insecure --days 365
"""
from __future__ import annotations

import getpass
import os
import sys

# The discovery script lives in a sibling folder during development; PyInstaller bundles it.
_here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(_here), "prism-discovery"))

import pc_export          # noqa: E402
import pc_stats           # noqa: E402
import prism_discovery    # noqa: E402

FROZEN = getattr(sys, "frozen", False)
# Folder of the executable (or of this script): downloaded API specs are cached there.
APP_DIR = os.path.dirname(sys.executable) if FROZEN else _here
DISCOVERY_ERRORS = {2: "identifiants refusés", 3: "erreur de certificat TLS", 4: "Prism Central injoignable"}


def _ask(prompt: str, default: str | None = None) -> str:
    suffix = f" [{default}]" if default else ""
    val = input(f"{prompt}{suffix} : ").strip()
    return val or (default or "")


def _yes(prompt: str, default: bool = True) -> bool:
    d = "O/n" if default else "o/N"
    val = input(f"{prompt} ({d}) : ").strip().lower()
    return default if not val else val in ("o", "oui", "y", "yes")


def interactive() -> int:
    print("=" * 60)
    print(" Nutanix Prism Central : découverte des API et export Excel")
    print("=" * 60)
    host = _ask("Adresse de Prism Central (FQDN ou IP)")
    while not host:
        host = _ask("Adresse de Prism Central (FQDN ou IP)")
    port = _ask("Port", "9440")
    user = _ask("Utilisateur", "admin")
    password = getpass.getpass(f"Mot de passe pour {user} : ")
    insecure = _yes("Ignorer la vérification du certificat (certificat auto-signé) ?", True)

    # Pass the password to both tools without putting it on a command line.
    os.environ["PC_PASSWORD"] = password
    os.environ["PRISM_PASSWORD"] = password
    tls = ["--insecure"] if insecure else []

    while True:
        print("\nQue voulez-vous faire ?")
        print("  1. Lister les API disponibles (découverte, fichier JSON)")
        print("  2. Exporter les données vers Excel (toutes les API disponibles)")
        print("  3. Exporter certaines entités seulement (ex. vms,hosts,clusters)")
        print("  4. Exporter la consommation CPU/RAM (instantané + historique)")
        print("  5. Quitter")
        choice = _ask("Choix", "2")
        try:
            if choice == "1":
                rc = prism_discovery.main(["--host", host, "--port", port, "-u", user, *tls,
                                           "--spec-dir", os.path.join(APP_DIR, "specs")])
                if rc:
                    print(f"\nErreur : {DISCOVERY_ERRORS.get(rc, f'code {rc}')}")
            elif choice == "2":
                pc_export.main(["--host", host, "--port", port, "--user", user, *tls])
            elif choice == "3":
                only = _ask("Entités (séparées par des virgules)", "vms,clusters,hosts,subnets")
                pc_export.main(["--host", host, "--port", port, "--user", user, *tls, "--only", only])
            elif choice == "4":
                days = _ask("Historique : nombre de jours", "365")
                step = _ask("Pas de l'historique : jour (j) ou heure (h)", "j")
                interval = "3600" if step.lower().startswith("h") else "86400"
                levels = _ask("Niveaux (cluster,host,vm)", "cluster,host,vm")
                pc_stats.main(["--host", host, "--port", port, "--user", user, *tls,
                               "--days", days, "--interval", interval, "--levels", levels])
            elif choice == "5":
                return 0
            else:
                print("Choix invalide.")
        except SystemExit as e:  # the tools exit on fatal errors; keep the menu open
            if e.code not in (0, None):
                print(f"\nErreur : {e.code}")


def _attach_console() -> bool:
    """The Windows exe is built without a console (--windowed). For command-line use,
    write to the console it was started from, or open a new one. True if a new one was opened."""
    if os.name != "nt" or not FROZEN or sys.stdout is not None:
        return False
    import ctypes
    k32 = ctypes.windll.kernel32
    new = False
    if not k32.AttachConsole(-1):  # -1 = the parent process's console (cmd / PowerShell)
        k32.AllocConsole()
        new = True
    sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)
    sys.stderr = sys.stdout
    sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
    return new


def gui() -> int:
    try:
        import prism_gui
    except ImportError as e:  # PySide6 missing (script run from source): text menu instead
        print(f"Interface graphique indisponible ({e.name}) : menu texte.")
        return interactive()
    return prism_gui.main(APP_DIR)


NEW_CONSOLE = False


def main() -> int:
    global NEW_CONSOLE
    args = sys.argv[1:]
    if not args:
        return gui()
    NEW_CONSOLE = _attach_console()
    cmd, rest = args[0], args[1:]
    if cmd in ("console", "menu"):
        return interactive()
    if cmd == "discover":
        return prism_discovery.main(rest)
    if cmd == "export":
        return pc_export.main(rest)
    if cmd == "stats":
        return pc_stats.main(rest)
    print(__doc__)
    return 2


if __name__ == "__main__":
    code = 0
    try:
        code = main()
    except KeyboardInterrupt:
        print("\nAnnulé.")
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 1
        if e.code not in (0, None) and not isinstance(e.code, int):
            print(e.code)
    except Exception as e:  # show the error instead of a window that closes at once
        print(f"\nErreur inattendue : {e!r}")
        code = 1
    if NEW_CONSOLE:  # console opened by us: keep it visible until the user reads it
        input("\nAppuyez sur Entrée pour fermer…")
    sys.exit(code)
