#!/usr/bin/env python3
"""
Nutanix Prism Central -> Excel: CPU and RAM consumption (v4 stats APIs).

Writes one workbook with three sheets:
  Instantané  latest value per cluster, host and VM (CPU %, GHz, RAM %, GiB)
  Historique  one row per day (by default) and per cluster, host and VM over a period
              (default 365 days), with the average and the peak of each day
  Résumé      run parameters and every API call made, with its status

APIs used (Prism Central pc.2024.3 / 7.x and later):
  GET /api/clustermgmt/<v>/stats/clusters/{extId}
  GET /api/clustermgmt/<v>/stats/clusters/{clusterExtId}/hosts/{extId}
  GET /api/vmm/<v>/ahv/stats/vms            (all VMs, paged)
      falls back to GET /api/vmm/<v>/ahv/stats/vms/{extId} one VM at a time
All take $startTime, $endTime (ISO-8601), $samplingInterval (seconds) and $statType.

Examples
  python pc_stats.py --host pc.example.local --insecure
  python pc_stats.py --host pc.example.local --days 90 --interval 3600 --levels cluster,host
"""
from __future__ import annotations

import argparse
import datetime as dt
import getpass
import json
import os
import re
import sys
from typing import Any, Iterable

import urllib3
from openpyxl import Workbook
from openpyxl.styles import Font

from pc_export import (HEADER_FILL, HEADER_FONT, ApiUnavailable, PrismClient, V4_APIS,
                       _raise_for, fetch_v4, write_sheet)

UTC = dt.timezone.utc
GHZ = 1e9
GIB = 1024 ** 3

# Metric names from the Nutanix v4 SDK (clustermgmt ClusterStats / HostStats, vmm VmStatsTuple).
# Each value is a list of candidates, first one present wins.
CPU_PCT = ["hypervisorCpuUsagePpm"]
CPU_USED_HZ = ["cpuUsageHz"]
CPU_CAP_HZ = ["cpuCapacityHz"]
MEM_PCT = ["aggregateHypervisorMemoryUsagePpm", "overallMemoryUsagePpm"]
MEM_USED_B = ["overallMemoryUsageBytes"]
MEM_CAP_B = ["memoryCapacityBytes"]
VM_CPU_PCT = ["hypervisorCpuUsagePpm"]
VM_MEM_PCT = ["memoryUsagePpm", "hypervisorMemoryUsagePpm", "guestMemoryUsagePpm"]
VM_MEM_USED_B = ["memoryUsageBytes"]
VM_SELECT = ",".join(f"stats/{m}" for m in
                     ["timestamp", "hypervisorCpuUsagePpm", "memoryUsagePpm",
                      "hypervisorMemoryUsagePpm", "guestMemoryUsagePpm", "memoryUsageBytes"])

SNAP_HEADERS = ["Niveau", "Cluster", "Hôte", "Nom", "Horodatage",
                "CPU utilisé (%)", "CPU utilisé (GHz)", "CPU capacité (GHz)", "vCPU",
                "RAM utilisée (%)", "RAM utilisée (Go)", "RAM capacité (Go)"]
HIST_HEADERS = ["Niveau", "Cluster", "Hôte", "Nom", "Date",
                "CPU moyen (%)", "CPU max (%)", "CPU moyen (GHz)", "CPU max (GHz)",
                "CPU capacité (GHz)", "vCPU",
                "RAM moyenne (%)", "RAM max (%)", "RAM moyenne (Go)", "RAM max (Go)",
                "RAM capacité (Go)"]
LEVELS = {"cluster": "Cluster", "host": "Hôte", "vm": "VM"}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def iso(t: dt.datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s: Any) -> dt.datetime | None:
    if not isinstance(s, str):
        return None
    s = s.replace("Z", "+00:00")
    m = re.match(r"(.*T\d\d:\d\d:\d\d)(\.\d+)?(.*)$", s)  # Python <3.11 dislikes 9-digit fractions
    if m:
        s = m.group(1) + (m.group(2) or "")[:7] + m.group(3)
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=UTC)
    return t.astimezone().replace(tzinfo=None)  # local time, naive (what Excel shows)


def series(stats: dict, names: list[str]) -> dict[dt.datetime, float]:
    """{local time: value} for the first metric in names that has data."""
    for n in names:
        pts = stats.get(n)
        if isinstance(pts, list) and pts:
            out = {}
            for p in pts:
                t = parse_ts((p or {}).get("timestamp"))
                v = (p or {}).get("value")
                if t is not None and isinstance(v, (int, float)):
                    out[t] = float(v)
            if out:
                return out
    return {}


def tuples_to_metrics(tuples: list[dict]) -> dict[str, list[dict]]:
    """VM stats come as [{timestamp, metricA, metricB}...]: pivot to {metric: [{timestamp, value}]}."""
    out: dict[str, list[dict]] = {}
    for tp in tuples or []:
        ts = tp.get("timestamp")
        for k, v in tp.items():
            if k != "timestamp" and isinstance(v, (int, float)) and not k.startswith("$"):
                out.setdefault(k, []).append({"timestamp": ts, "value": v})
    return out


def last(s: dict[dt.datetime, float]) -> tuple[dt.datetime | None, float | None]:
    if not s:
        return None, None
    t = max(s)
    return t, s[t]


def scale(v: float | None, div: float, nd: int = 2) -> float | None:
    return None if v is None else round(v / div, nd)


def bucket(t: dt.datetime, interval: int) -> dt.datetime | dt.date:
    return t.date() if interval >= 86400 else t.replace(second=0, microsecond=0)


# --------------------------------------------------------------------------- #
# Stats client
# --------------------------------------------------------------------------- #
class Stats:
    def __init__(self, c: PrismClient, versions: list[str]):
        self.c = c
        self.versions = versions
        self.ver: dict[str, str] = {}          # namespace -> working version
        self.calls: list[tuple] = []          # (what, call, status, detail)

    def get(self, ns: str, path: str, params: dict, what: str, log: bool = True) -> dict:
        """GET /api/<ns>/<v>/<path>, trying each version until one is not 404."""
        tried = [self.ver[ns]] if ns in self.ver else self.versions
        r = None
        for v in tried:
            url = f"{ns}/{v}/{path}"
            r = self.c.request("GET", url, params=params)
            if r.status_code != 404 or ns in self.ver:
                break
        try:
            _raise_for(r, url)
        except ApiUnavailable as e:
            if log:
                self.calls.append((what, f"GET /api/{url}", "erreur", str(e)))
            raise
        self.ver.setdefault(ns, v)
        return r.json()

    def window(self, start: dt.datetime, end: dt.datetime, interval: int, stat: str) -> dict:
        return {"$startTime": iso(start), "$endTime": iso(end),
                "$samplingInterval": interval, "$statType": stat}

    def cluster(self, ext: str, params: dict, what: str) -> dict:
        d = self.get("clustermgmt", f"stats/clusters/{ext}", params, what).get("data") or {}
        return d[0] if isinstance(d, list) and d else d

    def host(self, cluster_ext: str, ext: str, params: dict, what: str) -> dict:
        d = self.get("clustermgmt", f"stats/clusters/{cluster_ext}/hosts/{ext}", params, what)
        d = d.get("data") or {}
        return d[0] if isinstance(d, list) and d else d

    def vms(self, vm_ids: list[str], params: dict, what: str) -> dict[str, dict]:
        """{vm extId: {metric: [{timestamp, value}]}} for all VMs."""
        out: dict[str, dict] = {}
        for sel in (VM_SELECT, None):
            try:
                page = 0
                while True:
                    p = dict(params, **{"$page": page, "$limit": 100})
                    if sel:
                        p["$select"] = sel
                    data = self.get("vmm", "ahv/stats/vms", p, what, log=False).get("data") or []
                    for item in data:
                        if item.get("extId"):
                            out[item["extId"]] = tuples_to_metrics(item.get("stats"))
                    page += 1
                    if len(data) < 100:
                        break
                self.calls.append((what, "GET /api/vmm/…/ahv/stats/vms", "ok",
                                   f"{len(out)} VM" + ("" if sel else " (sans $select)")))
                return out
            except ApiUnavailable as e:
                if sel and "HTTP 400" in str(e):
                    continue  # retry without $select
                self.calls.append((what, "GET /api/vmm/…/ahv/stats/vms", "erreur",
                                   f"{e} ; repli : un appel par VM"))
                break
        # Fallback: one call per VM.
        ok = 0
        for i, vid in enumerate(vm_ids, 1):
            print(f"\r    VM {i}/{len(vm_ids)} ", end="", flush=True)
            try:
                d = self.get("vmm", f"ahv/stats/vms/{vid}", params, what, log=False).get("data") or {}
            except ApiUnavailable:
                continue
            out[vid] = tuples_to_metrics(d.get("stats") if isinstance(d, dict) else None)
            ok += 1
        self.calls.append((what, "GET /api/vmm/…/ahv/stats/vms/{extId}", "ok",
                           f"{ok}/{len(vm_ids)} VM, un appel par VM"))
        return out


# --------------------------------------------------------------------------- #
# Inventory
# --------------------------------------------------------------------------- #
def inventory(c: PrismClient, versions: str, levels: set[str]):
    def get(name):
        d = dict(V4_APIS[name])
        return fetch_v4(c, d, versions, 100)

    clusters = [x for x in get("Clusters")
                if "PRISM_CENTRAL" not in json.dumps((x.get("config") or {}).get("clusterFunction"))]
    hosts = get("Hosts") if "host" in levels else []
    vms = get("VMs") if "vm" in levels else []
    return clusters, hosts, vms


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Export Nutanix cluster, host and VM CPU/RAM usage to Excel.")
    p.add_argument("--host", help="Prism Central FQDN or IP (prompted if omitted)")
    p.add_argument("--port", type=int, default=9440)
    p.add_argument("--user", help="User name (prompted if omitted; or env PC_USER)")
    p.add_argument("--days", type=int, default=365, help="History length in days (default 365)")
    p.add_argument("--interval", type=int, default=86400,
                   help="History sampling interval in seconds (default 86400 = 1 day)")
    p.add_argument("--levels", default="cluster,host,vm", help="cluster,host,vm (default all three)")
    p.add_argument("--no-history", action="store_true", help="Only the current values")
    p.add_argument("--v4-version", default="v4.0,v4.1,v4.2",
                   help="v4 namespace versions to try in order (default v4.0,v4.1,v4.2)")
    p.add_argument("--json", action="store_true", help="Also save the raw stats as JSON")
    p.add_argument("--out", help="Output .xlsx (default prism_cpu_ram_<host>_<timestamp>.xlsx)")
    p.add_argument("--insecure", action="store_true", help="Do not verify the TLS certificate")
    p.add_argument("--ca-bundle", help="CA bundle file to verify Prism Central's certificate")
    p.add_argument("--timeout", type=int, default=120)
    p.add_argument("--http", action="store_true", help=argparse.SUPPRESS)  # local testing only
    return p.parse_args(argv)


def main(argv: Iterable[str] | None = None) -> int:
    a = parse_args(argv)
    levels = {x.strip().lower() for x in a.levels.split(",") if x.strip()}
    if not levels <= set(LEVELS):
        raise SystemExit(f"--levels: valeurs possibles {', '.join(LEVELS)}")
    host = a.host or input("Prism Central host (FQDN or IP): ").strip()
    user = a.user or os.environ.get("PC_USER") or input("User name: ").strip()
    password = os.environ.get("PC_PASSWORD") or getpass.getpass(f"Password for {user}: ")
    verify: bool | str = a.ca_bundle or (not a.insecure)
    if a.insecure:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    c = PrismClient(host, a.port, user, password, verify, a.timeout,
                    scheme="http" if a.http else "https")
    print(f"Connexion à {host}:{a.port} ({user}) …")
    c.check_login()

    versions = [v.strip() for v in a.v4_version.split(",") if v.strip()]
    st = Stats(c, versions)
    print("Inventaire (clusters, hôtes, VM) …")
    clusters, hosts, vms = inventory(c, a.v4_version, levels)
    cl_name = {x.get("extId"): x.get("name") for x in clusters}
    host_name = {x.get("extId"): x.get("hostName") for x in hosts}
    print(f"  {len(clusters)} cluster(s), {len(hosts)} hôte(s), {len(vms)} VM")

    now = dt.datetime.now(UTC).replace(microsecond=0)
    snap_p = st.window(now - dt.timedelta(hours=1), now, 300, "AVG")
    hist_start = (now - dt.timedelta(days=a.days)).replace(hour=0, minute=0, second=0) \
        if a.interval >= 86400 else now - dt.timedelta(days=a.days)
    want_hist = not a.no_history
    avg_p = st.window(hist_start, now, a.interval, "AVG")
    max_p = st.window(hist_start, now, a.interval, "MAX")

    snap_rows: list[list] = []
    hist_rows: list[list] = []
    raw: dict[str, Any] = {}

    def add(level: str, cluster: str | None, hostn: str | None, name: str | None,
            snap: dict, avg: dict, mx: dict, vcpu=None, mem_cap_cfg=None):
        if level == "VM":
            cpu, cpu_hz, cap_hz = VM_CPU_PCT, [], []
            memp, memb, memcap = VM_MEM_PCT, VM_MEM_USED_B, []
        else:
            cpu, cpu_hz, cap_hz = CPU_PCT, CPU_USED_HZ, CPU_CAP_HZ
            memp, memb, memcap = MEM_PCT, MEM_USED_B, MEM_CAP_B
        # Instantané
        t, cpu_v = last(series(snap, cpu))
        _, mem_v = last(series(snap, memp))
        _, hz = last(series(snap, cpu_hz))
        _, caphz = last(series(snap, cap_hz))
        _, mb = last(series(snap, memb))
        _, mcap = last(series(snap, memcap))
        mcap = mcap if mcap is not None else mem_cap_cfg
        if mb is None and mem_v is not None and mcap:
            mb = mcap * mem_v / 1e6
        snap_rows.append([level, cluster, hostn, name, t,
                          scale(cpu_v, 1e4), scale(hz, GHZ), scale(caphz, GHZ), vcpu,
                          scale(mem_v, 1e4), scale(mb, GIB), scale(mcap, GIB)])
        if not want_hist:
            return
        # Historique: merge avg and max series by bucket.
        cols = {
            "cpu_a": series(avg, cpu), "cpu_m": series(mx, cpu),
            "hz_a": series(avg, cpu_hz), "hz_m": series(mx, cpu_hz),
            "cap": series(avg, cap_hz),
            "mem_a": series(avg, memp), "mem_m": series(mx, memp),
            "mb_a": series(avg, memb), "mb_m": series(mx, memb),
            "mcap": series(avg, memcap),
        }
        by: dict[Any, dict] = {}
        for k, s in cols.items():
            for tt, v in s.items():
                by.setdefault(bucket(tt, a.interval), {})[k] = v
        for b in sorted(by):
            v = by[b]
            cap_b = v.get("mcap", mem_cap_cfg)
            hist_rows.append([
                level, cluster, hostn, name, b,
                scale(v.get("cpu_a"), 1e4), scale(v.get("cpu_m"), 1e4),
                scale(v.get("hz_a"), GHZ), scale(v.get("hz_m"), GHZ), scale(v.get("cap"), GHZ), vcpu,
                scale(v.get("mem_a"), 1e4), scale(v.get("mem_m"), 1e4),
                scale(v.get("mb_a"), GIB), scale(v.get("mb_m"), GIB), scale(cap_b, GIB)])

    def three(fn, label):
        """Run fn for the snapshot, avg and max windows; {} on errors."""
        res = []
        for tag, p in (("instantané", snap_p), ("moyenne", avg_p), ("max", max_p)):
            if tag != "instantané" and not want_hist:
                res.append({}); continue
            try:
                res.append(fn(p, f"{label} ({tag})"))
            except ApiUnavailable as e:
                print(f"    {label} ({tag}) : {e}")
                res.append({})
        return res

    if "cluster" in levels:
        print("Statistiques des clusters …")
        for cl in clusters:
            ext = cl.get("extId")
            s, av, mx = three(lambda p, w: st.cluster(ext, p, w), f"Cluster {cl.get('name')}")
            raw[f"cluster:{cl.get('name')}"] = {"snapshot": s, "avg": av, "max": mx}
            add("Cluster", cl.get("name"), None, cl.get("name"), s, av, mx)
        st.calls.append(("Clusters", "GET /api/clustermgmt/…/stats/clusters/{extId}", "fait",
                         f"{len(clusters)} cluster(s)"))

    if "host" in levels:
        print("Statistiques des hôtes …")
        for i, h in enumerate(hosts, 1):
            cext = (h.get("cluster") or {}).get("uuid") or (h.get("cluster") or {}).get("extId")
            cname = (h.get("cluster") or {}).get("name") or cl_name.get(cext)
            if cext not in cl_name:  # host of the Prism Central itself, or unknown cluster
                continue
            print(f"\r  {i}/{len(hosts)} {h.get('hostName')}            ", end="", flush=True)
            s, av, mx = three(lambda p, w: st.host(cext, h.get("extId"), p, w), f"Hôte {h.get('hostName')}")
            raw[f"host:{h.get('hostName')}"] = {"snapshot": s, "avg": av, "max": mx}
            add("Hôte", cname, h.get("hostName"), h.get("hostName"), s, av, mx)
        print()
        st.calls.append(("Hôtes", "GET /api/clustermgmt/…/stats/clusters/{c}/hosts/{extId}", "fait",
                         f"{len(hosts)} hôte(s)"))

    if "vm" in levels:
        print("Statistiques des VM …")
        ids = [v.get("extId") for v in vms if v.get("extId")]
        s, av, mx = three(lambda p, w: st.vms(ids, p, w), "VM")
        print()
        for v in sorted(vms, key=lambda x: (cl_name.get((x.get("cluster") or {}).get("extId")) or "",
                                            x.get("name") or "")):
            vid = v.get("extId")
            vcpu = (v.get("numSockets") or 0) * (v.get("numCoresPerSocket") or 1) or None
            add("VM", cl_name.get((v.get("cluster") or {}).get("extId")),
                host_name.get((v.get("host") or {}).get("extId")), v.get("name"),
                (s or {}).get(vid, {}), (av or {}).get(vid, {}), (mx or {}).get(vid, {}),
                vcpu=vcpu, mem_cap_cfg=v.get("memorySizeBytes"))
        raw["vms"] = {"snapshot": s, "avg": av, "max": mx}

    # ---- workbook
    wb = Workbook()
    summary = wb.active
    summary.title = "Résumé"
    write_sheet(wb, "Instantané", SNAP_HEADERS, snap_rows)
    if want_hist:  # an Excel sheet holds 1,048,576 rows: split if needed
        step = 1_000_000
        for i in range(0, max(len(hist_rows), 1), step):
            write_sheet(wb, "Historique" + (f" ({i // step + 1})" if i else ""),
                        HIST_HEADERS, hist_rows[i:i + step])
    for ws in wb.worksheets[1:]:
        for col in ws.iter_cols(min_row=2):
            for cell in col:
                if isinstance(cell.value, dt.datetime):
                    cell.number_format = "dd/mm/yyyy hh:mm"
                elif isinstance(cell.value, dt.date):
                    cell.number_format = "dd/mm/yyyy"
        ws.column_dimensions["E"].width = 17

    info = [("Prism Central", host), ("Exporté par", user),
            ("Exporté le", dt.datetime.now().strftime("%d/%m/%Y %H:%M")),
            ("Instantané", "valeur la plus récente sur la dernière heure (pas de 5 min)"),
            ("Historique", f"{a.days} jours, pas de {a.interval} s, moyenne et max par période"
             if want_hist else "non demandé"),
            ("Niveaux", ", ".join(LEVELS[l] for l in LEVELS if l in levels)),
            ("Versions d'API", ", ".join(f"{k} {v}" for k, v in st.ver.items()) or "-")]
    for k, v in info:
        summary.append([k, v])
        summary.cell(summary.max_row, 1).font = Font(bold=True)
    summary.append([])
    summary.append(["Élément", "Appel API", "Statut", "Détail"])
    for cell in summary[summary.max_row]:
        cell.font = HEADER_FONT; cell.fill = HEADER_FILL
    for r in st.calls:
        summary.append(list(r))
    for col, w in zip("ABCD", (30, 60, 10, 60)):
        summary.column_dimensions[col].width = w

    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out = a.out or f"prism_cpu_ram_{re.sub(r'[^A-Za-z0-9.-]', '_', host)}_{stamp}.xlsx"
    wb.save(out)
    if a.json:
        with open(os.path.splitext(out)[0] + ".json", "w") as f:
            json.dump(raw, f, indent=1, default=str)
    errors = sum(1 for r in st.calls if r[2] == "erreur")
    print(f"\nFichier enregistré : {out}  ({len(snap_rows)} lignes instantané, "
          f"{len(hist_rows)} lignes historique, {errors} appel(s) en erreur)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("\nAnnulé.")
