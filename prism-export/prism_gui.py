"""Fenêtre PrismTool (même style que PrismViz).

Une fenêtre de connexion (adresse, port, utilisateur, mot de passe, certificat),
puis une fenêtre principale sombre :
  - une rangée de boutons pour choisir l'action (découverte, export, CPU/RAM) ;
  - les options de l'action choisie ;
  - « ▶ Lancer », un journal qui affiche ce que fait l'outil, et des boutons
    pour ouvrir le fichier produit ou son dossier.

Les outils (prism_discovery, pc_export, pc_stats) tournent dans un thread de
travail : la fenêtre ne gèle jamais. Leur texte (print) est recopié dans le journal.
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import subprocess
import sys
import traceback

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import pc_export
import pc_stats
import prism_discovery

DARK = """
QWidget { background:#0f1115; color:#e5e9f0; font-size:13px; }
QComboBox, QLineEdit, QPushButton { background:#222633; border:1px solid #2e3444;
    border-radius:6px; padding:5px 9px; }
QPushButton:hover { border-color:#3b82f6; }
QPushButton:checked { background:#3b82f6; border-color:#3b82f6; color:white; }
QPushButton:disabled { color:#5b6375; }
QPushButton#run { background:#16a34a; border-color:#16a34a; color:white; font-weight:bold; }
QPushButton#run:disabled { background:#1d3a28; border-color:#1d3a28; color:#8b93a7; }
QPlainTextEdit { background:#161922; border:1px solid #2e3444; border-radius:6px; }
QCheckBox::indicator { width:14px; height:14px; border:1px solid #4b5567;
    border-radius:3px; background:#222633; }
QCheckBox::indicator:checked { background:#3b82f6; border-color:#3b82f6; }
QLabel#hint { color:#8b93a7; }
QLabel#title { font-size:16px; font-weight:bold; }
"""

ERR_COLOR = "#ef4444"
OK_COLOR = "#22c55e"
MUTED = "color:#8b93a7;"

# Durées proposées pour l'historique CPU/RAM (libellé -> jours).
HISTORY = [("7 j", 7), ("30 j", 30), ("90 j", 90), ("180 j", 180), ("1 a", 365)]
DISCOVERY_ERRORS = {2: "identifiants refusés", 3: "erreur de certificat TLS", 4: "Prism Central injoignable"}


# --------------------------------------------------------------------------- #
# Connexion
# --------------------------------------------------------------------------- #
class ConnectDialog(QDialog):
    """Même dialogue que PrismViz."""

    def __init__(self, parent=None, previous: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle("Connexion à Prism Central")
        self.setMinimumWidth(380)
        prev = previous or {}

        self.host_edit = QLineEdit(prev.get("host", ""))
        self.host_edit.setPlaceholderText("FQDN ou IP")
        self.port_edit = QLineEdit(str(prev.get("port", "9440")))
        self.user_edit = QLineEdit(prev.get("user", "admin"))
        self.password_edit = QLineEdit()
        self.password_edit.setEchoMode(QLineEdit.Password)
        self.insecure_check = QCheckBox("Ignorer la vérification du certificat (auto-signé)")
        self.insecure_check.setChecked(prev.get("insecure", True))

        form = QFormLayout()
        form.addRow("Adresse", self.host_edit)
        form.addRow("Port", self.port_edit)
        form.addRow("Utilisateur", self.user_edit)
        form.addRow("Mot de passe", self.password_edit)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Se connecter")
        buttons.button(QDialogButtonBox.Cancel).setText("Annuler")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.insecure_check)
        layout.addWidget(buttons)
        (self.password_edit if prev.get("host") else self.host_edit).setFocus()

    def values(self) -> dict:
        port = self.port_edit.text().strip() or "9440"
        if not port.isdigit():
            port = "9440"
        return {
            "host": self.host_edit.text().strip(),
            "port": port,
            "user": self.user_edit.text().strip() or "admin",
            "password": self.password_edit.text(),
            "insecure": self.insecure_check.isChecked(),
        }


def check_connection(vals: dict) -> str | None:
    """Teste les identifiants. Renvoie None si tout va bien, sinon un message en français."""
    import requests
    import urllib3

    if vals["insecure"]:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    c = pc_export.PrismClient(vals["host"], int(vals["port"]), vals["user"], vals["password"],
                              not vals["insecure"], 20)
    try:
        r = c.s.get(f"{c.base}/nutanix/v3/users/me", timeout=20, verify=c.verify)
    except requests.exceptions.SSLError:
        return ("Le certificat de Prism Central n'est pas reconnu.\n"
                "Cochez « Ignorer la vérification du certificat ».")
    except requests.RequestException:
        return "Prism Central est injoignable. Vérifiez l'adresse, le port et le réseau."
    if r.status_code == 401:
        return "Identifiants refusés. Vérifiez l'utilisateur et le mot de passe."
    if r.status_code >= 400 and r.status_code != 404:
        return f"Erreur de connexion : HTTP {r.status_code}"
    return None


# --------------------------------------------------------------------------- #
# Exécution des outils en arrière-plan
# --------------------------------------------------------------------------- #
class _Stream:
    """Remplace sys.stdout / sys.stderr pendant une tâche : le texte part vers le journal."""

    def __init__(self, signal):
        self._signal = signal

    def write(self, text):
        if text:
            self._signal.emit(text)
        return len(text or "")

    def flush(self):
        pass

    def isatty(self):
        return False


class Job(QObject):
    """Lance une fonction main(argv) d'un outil dans un QThread."""

    output = Signal(str)
    finished = Signal(object, object)  # (code, message d'erreur ou None)

    def __init__(self, func, argv):
        super().__init__()
        self._func, self._argv = func, argv

    def run(self):
        stream = _Stream(self.output)
        old = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = stream
        code, err = 0, None
        try:
            code = self._func(self._argv) or 0
        except SystemExit as e:
            if isinstance(e.code, int) or e.code is None:
                code = e.code or 0
            else:
                code, err = 1, str(e.code)
        except Exception as e:  # noqa: BLE001 — on affiche tout plutôt que de planter
            code, err = 1, f"Erreur inattendue : {e!r}"
            stream.write(traceback.format_exc())
        finally:
            sys.stdout, sys.stderr = old
        self.finished.emit(code, err)


# --------------------------------------------------------------------------- #
# Fenêtre principale
# --------------------------------------------------------------------------- #
class MainWindow(QMainWindow):
    ACTIONS = [
        ("discover", "🔎 Lister les API"),
        ("export_all", "⬇ Export Excel complet"),
        ("export_some", "☑ Export de certaines entités"),
        ("stats", "📈 Consommation CPU / RAM"),
    ]

    def __init__(self, conn: dict, app_dir: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("PrismTool — découverte des API et export Excel")
        self.resize(1000, 700)
        self.conn = conn
        self.app_dir = app_dir
        self.out_dir = default_output_dir()
        self.last_file: str | None = None
        self._thread: QThread | None = None
        self._job: Job | None = None
        self._action = "export_all"
        self._build_ui()

    # ---- construction -----------------------------------------------------
    def _build_ui(self) -> None:
        # Ligne 1 : connexion + dossier de sortie
        top = QHBoxLayout()
        self.conn_label = QLabel()
        self._update_conn_label()
        top.addWidget(self.conn_label)
        self.btn_reconnect = QPushButton("🔌 Changer de connexion")
        self.btn_reconnect.clicked.connect(self._reconnect)
        top.addWidget(self.btn_reconnect)
        top.addStretch(1)
        top.addWidget(QLabel("Dossier de sortie :"))
        self.out_edit = QLineEdit(self.out_dir)
        self.out_edit.setReadOnly(True)
        self.out_edit.setMinimumWidth(260)
        top.addWidget(self.out_edit)
        b = QPushButton("Changer…")
        b.clicked.connect(self._choose_dir)
        top.addWidget(b)

        # Ligne 2 : les actions, en boutons (comme les périodes de PrismViz)
        actions = QHBoxLayout()
        self._action_buttons: dict[str, QPushButton] = {}
        group = QButtonGroup(self)
        group.setExclusive(True)
        for key, label in self.ACTIONS:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setChecked(key == self._action)
            btn.clicked.connect(lambda _=False, k=key: self.set_action(k))
            group.addButton(btn)
            self._action_buttons[key] = btn
            actions.addWidget(btn)
        actions.addStretch(1)

        # Options de chaque action
        self.options = QStackedWidget()
        self._pages = {
            "discover": self._page_discover(),
            "export_all": self._page_export_all(),
            "export_some": self._page_export_some(),
            "stats": self._page_stats(),
        }
        for page in self._pages.values():
            self.options.addWidget(page)
        self.options.setMaximumHeight(170)

        # Ligne de lancement
        run = QHBoxLayout()
        self.btn_run = QPushButton("▶ Lancer")
        self.btn_run.setObjectName("run")
        self.btn_run.setMinimumWidth(140)
        self.btn_run.clicked.connect(self.run_action)
        self.btn_open = QPushButton("📄 Ouvrir le fichier")
        self.btn_open.clicked.connect(self._open_file)
        self.btn_open.setEnabled(False)
        self.btn_folder = QPushButton("📂 Ouvrir le dossier")
        self.btn_folder.clicked.connect(self._open_folder)
        self.btn_clear = QPushButton("Effacer le journal")
        run.addWidget(self.btn_run)
        run.addWidget(self.btn_open)
        run.addWidget(self.btn_folder)
        run.addStretch(1)
        run.addWidget(self.btn_clear)

        # Journal
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.log.setFont(mono)
        self.log.setPlaceholderText("Le déroulement de l'action s'affichera ici.")
        self.btn_clear.clicked.connect(self.log.clear)

        self.status = QLabel("Prêt.")
        self.status.setStyleSheet(MUTED)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addLayout(top)
        layout.addLayout(actions)
        layout.addWidget(self.options)
        layout.addLayout(run)
        layout.addWidget(self.log, stretch=1)
        layout.addWidget(self.status)
        self.setCentralWidget(central)
        self.set_action(self._action)

    @staticmethod
    def _hint(text: str) -> QLabel:
        lbl = QLabel(text)
        lbl.setObjectName("hint")
        lbl.setWordWrap(True)
        return lbl

    def _page_discover(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(self._hint(
            "Teste chaque API v3 et v4 de Prism Central et indique celles qui répondent. "
            "Résultat : un fichier JSON et un tableau dans le journal."))
        self.chk_online = QCheckBox("Lire la liste des API v4 sur developers.nutanix.com "
                                    "(sinon : liste intégrée à l'outil)")
        self.chk_online.setChecked(True)
        v.addWidget(self.chk_online)
        v.addStretch(1)
        return w

    def _page_export_all(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(self._hint(
            "Exporte toutes les API disponibles vers un fichier Excel : une feuille par type "
            "d'objet (VMs, Clusters, Hosts…) et une feuille Summary."))
        self.chk_raw_all = QCheckBox("Toutes les colonnes (sinon : colonnes principales)")
        self.chk_json_all = QCheckBox("Enregistrer aussi les données brutes en JSON")
        v.addWidget(self.chk_raw_all)
        v.addWidget(self.chk_json_all)
        v.addStretch(1)
        return w

    def _page_export_some(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        head = QHBoxLayout()
        hint = self._hint("Cochez les entités à exporter :")
        hint.setWordWrap(False)
        head.addWidget(hint)
        head.addStretch(1)
        for text, state in (("Tout cocher", True), ("Tout décocher", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _=False, s=state: self._check_all(s))
            head.addWidget(b)
        self.chk_raw_some = QCheckBox("Toutes les colonnes")
        head.addWidget(self.chk_raw_some)
        v.addLayout(head)
        grid = QGridLayout()
        self.entity_checks: dict[str, QCheckBox] = {}
        default = {"VMs", "Clusters", "Hosts", "Subnets"}
        for i, name in enumerate(pc_export.V4_APIS):
            cb = QCheckBox(name)
            cb.setChecked(name in default)
            self.entity_checks[name] = cb
            grid.addWidget(cb, i // 6, i % 6)
        v.addLayout(grid)
        v.addStretch(1)
        return w

    def _page_stats(self) -> QWidget:
        w = QWidget()
        v = QVBoxLayout(w)
        v.addWidget(self._hint(
            "Exporte la consommation CPU / RAM vers Excel : un onglet « Instantané » "
            "(valeurs actuelles) et un onglet « Historique »."))

        row = QHBoxLayout()
        row.addWidget(QLabel("Historique :"))
        self._history_buttons: dict[int, QPushButton] = {}
        g = QButtonGroup(self)
        for label, days in HISTORY:
            b = QPushButton(label)
            b.setCheckable(True)
            b.setChecked(days == 365)
            g.addButton(b)
            self._history_buttons[days] = b
            row.addWidget(b)
        row.addSpacing(20)
        row.addWidget(QLabel("Pas :"))
        self.btn_day = QPushButton("par jour")
        self.btn_hour = QPushButton("par heure")
        g2 = QButtonGroup(self)
        for b in (self.btn_day, self.btn_hour):
            b.setCheckable(True)
            g2.addButton(b)
            row.addWidget(b)
        self.btn_day.setChecked(True)
        row.addStretch(1)
        v.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Niveaux :"))
        self.level_checks = {}
        for key, label in (("cluster", "Clusters"), ("host", "Hosts"), ("vm", "VMs")):
            cb = QCheckBox(label)
            cb.setChecked(True)
            self.level_checks[key] = cb
            row2.addWidget(cb)
        row2.addStretch(1)
        v.addLayout(row2)
        v.addWidget(self._hint("Astuce : le pas « par heure » sur 1 an avec toutes les VMs "
                               "peut être long et produire un gros fichier."))
        v.addStretch(1)
        return w

    # ---- actions ----------------------------------------------------------
    def set_action(self, key: str) -> None:
        self._action = key
        self._action_buttons[key].setChecked(True)
        self.options.setCurrentWidget(self._pages[key])

    def _check_all(self, state: bool) -> None:
        for cb in self.entity_checks.values():
            cb.setChecked(state)

    def _common(self) -> list[str]:
        c = self.conn
        return ["--host", c["host"], "--port", c["port"]] + (["--insecure"] if c["insecure"] else [])

    def _out_path(self, prefix: str, ext: str) -> str:
        host = re.sub(r"[^A-Za-z0-9.-]", "_", self.conn["host"])
        stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        return os.path.join(self.out_dir, f"{prefix}_{host}_{stamp}{ext}")

    def build_command(self):
        """Renvoie (fonction, argv, fichier produit) pour l'action choisie, ou None."""
        user = self.conn["user"]
        a = self._action
        if a == "discover":
            out = self._out_path("prism_discovery", ".json")
            argv = self._common() + ["-u", user, "--spec-dir", os.path.join(self.app_dir, "specs"),
                                     "--output", out]
            if not self.chk_online.isChecked():
                argv += ["--source", "catalog"]
            return prism_discovery.main, argv, out
        if a in ("export_all", "export_some"):
            out = self._out_path("prism_export", ".xlsx")
            argv = self._common() + ["--user", user, "--out", out]
            if a == "export_all":
                argv += ["--raw"] if self.chk_raw_all.isChecked() else []
                argv += ["--json"] if self.chk_json_all.isChecked() else []
            else:
                names = [n for n, cb in self.entity_checks.items() if cb.isChecked()]
                if not names:
                    QMessageBox.information(self, "Export", "Cochez au moins une entité.")
                    return None
                argv += ["--only", ",".join(names)]
                argv += ["--raw"] if self.chk_raw_some.isChecked() else []
            return pc_export.main, argv, out
        if a == "stats":
            levels = [k for k, cb in self.level_checks.items() if cb.isChecked()]
            if not levels:
                QMessageBox.information(self, "CPU / RAM", "Cochez au moins un niveau.")
                return None
            days = next(d for d, b in self._history_buttons.items() if b.isChecked())
            interval = "3600" if self.btn_hour.isChecked() else "86400"
            out = self._out_path("prism_cpu_ram", ".xlsx")
            argv = self._common() + ["--user", user, "--days", str(days), "--interval", interval,
                                     "--levels", ",".join(levels), "--out", out]
            return pc_stats.main, argv, out
        return None

    def run_action(self) -> None:
        if self._thread is not None:
            return
        cmd = self.build_command()
        if cmd is None:
            return
        func, argv, out = cmd
        os.makedirs(self.out_dir, exist_ok=True)
        os.environ["PC_PASSWORD"] = self.conn["password"]
        os.environ["PRISM_PASSWORD"] = self.conn["password"]

        label = dict(self.ACTIONS)[self._action]
        self._append(f"\n===== {label} — {_dt.datetime.now():%H:%M:%S} =====\n")
        self._pending_out = out
        self._set_busy(True)
        self.status.setStyleSheet(MUTED)
        self.status.setText(f"{label} en cours…")

        self._thread = QThread(self)
        self._job = Job(func, argv)
        self._job.moveToThread(self._thread)
        self._thread.started.connect(self._job.run)
        self._job.output.connect(self._append)
        self._job.finished.connect(self._on_finished)
        self._thread.start()

    def _on_finished(self, code, err) -> None:
        self._thread.quit()
        self._thread.wait()
        self._thread = self._job = None
        self._set_busy(False)
        out = self._pending_out
        if code == 0 and err is None and os.path.exists(out):
            self.last_file = out
            self.btn_open.setEnabled(True)
            self.status.setStyleSheet(f"color:{OK_COLOR};")
            self.status.setText(f"Terminé. Fichier enregistré : {out}")
        elif code == 0 and err is None:
            self.status.setStyleSheet(MUTED)
            self.status.setText("Terminé.")
        else:
            if err is None and isinstance(code, int) and self._action == "discover":
                err = DISCOVERY_ERRORS.get(code, f"code {code}")
            msg = err or f"code {code}"
            msg = msg.replace("--insecure", "« Ignorer la vérification du certificat »")
            self._append(f"\nErreur : {msg}\n")
            self.status.setStyleSheet(f"color:{ERR_COLOR};")
            self.status.setText(f"Erreur : {msg.splitlines()[0]}")

    def _set_busy(self, busy: bool) -> None:
        self.btn_run.setEnabled(not busy)
        self.btn_run.setText("⏳ En cours…" if busy else "▶ Lancer")
        self.btn_reconnect.setEnabled(not busy)
        for b in self._action_buttons.values():
            b.setEnabled(not busy)
        self.options.setEnabled(not busy)
        if busy:
            QApplication.setOverrideCursor(Qt.BusyCursor)
        else:
            QApplication.restoreOverrideCursor()

    def _append(self, text: str) -> None:
        """Ajoute au journal ; « \\r » réécrit la ligne courante (barres de progression)."""
        cur = self.log.textCursor()
        cur.movePosition(QTextCursor.End)
        for part in re.split(r"(\r|\n)", text):
            if part == "\n":
                cur.insertText("\n")
            elif part == "\r":
                cur.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
                cur.removeSelectedText()
            elif part:
                cur.insertText(part)
        self.log.setTextCursor(cur)
        self.log.ensureCursorVisible()

    # ---- divers -----------------------------------------------------------
    def _update_conn_label(self) -> None:
        c = self.conn
        self.conn_label.setText(f"🟢 Connecté à <b>{c['host']}</b>:{c['port']} ({c['user']})")

    def _reconnect(self) -> None:
        vals = ask_connection(self.conn)
        if vals:
            self.conn = vals
            self._update_conn_label()
            self.status.setStyleSheet(MUTED)
            self.status.setText("Connexion changée.")

    def _choose_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Dossier de sortie", self.out_dir)
        if d:
            self.out_dir = d
            self.out_edit.setText(d)

    def _open_file(self) -> None:
        if self.last_file:
            _open_path(self.last_file)

    def _open_folder(self) -> None:
        os.makedirs(self.out_dir, exist_ok=True)
        _open_path(self.out_dir)

    def closeEvent(self, event) -> None:
        if self._thread is not None:
            r = QMessageBox.question(self, "PrismTool", "Une action est en cours. Quitter quand même ?")
            if r != QMessageBox.Yes:
                event.ignore()
                return
        event.accept()


def _open_path(path: str) -> None:
    if os.name == "nt":
        os.startfile(path)  # noqa: S606 — ouvre avec l'application Windows associée
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def default_output_dir() -> str:
    """Documents\\PrismTool si possible, sinon le dossier courant."""
    docs = os.path.join(os.path.expanduser("~"), "Documents")
    return os.path.join(docs, "PrismTool") if os.path.isdir(docs) else os.getcwd()


def ask_connection(previous: dict | None = None) -> dict | None:
    """Affiche le dialogue jusqu'à une connexion valide. None si l'utilisateur annule."""
    app = QApplication.instance()
    prev = previous
    while True:
        dlg = ConnectDialog(previous=prev)
        if dlg.exec() != QDialog.Accepted:
            return None
        vals = dlg.values()
        prev = vals
        if not vals["host"]:
            QMessageBox.warning(None, "Connexion", "Veuillez saisir l'adresse de Prism Central.")
            continue
        app.setOverrideCursor(Qt.WaitCursor)
        try:
            err = check_connection(vals)
        except Exception as e:  # noqa: BLE001
            err = f"Erreur inattendue : {e}"
        finally:
            app.restoreOverrideCursor()
        if err:
            QMessageBox.critical(None, "Connexion", err)
            continue
        return vals


def main(app_dir: str) -> int:
    # Exe « fenêtré » : pas de console, donc pas de sys.stdout. On évite tout plantage sur print().
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("PrismTool")
    app.setStyleSheet(DARK)
    vals = ask_connection()
    if vals is None:
        return 0
    win = MainWindow(vals, app_dir)
    win.show()
    return app.exec()
