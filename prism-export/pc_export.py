#!/usr/bin/env python3
"""
Nutanix Prism Central -> Excel exporter (first version).

What it does
  1. Connects to Prism Central with the user name and password you type at runtime.
  2. Discovers which list APIs are available on that Prism Central (probes each
     known endpoint and records whether it answers).
  3. Fetches every entity of each available API, page by page.
  4. Writes one sheet per entity type to an .xlsx workbook, plus a Summary sheet
     listing every API that was tried, its status and its row count.

Uses the v4 API by default (Prism Central pc.2024.3 / 7.x and later). Use --api v3
for older Prism Central versions.

Examples
  python pc_export.py --host pc.example.local --list            # only show available APIs
  python pc_export.py --host pc.example.local                   # export everything available
  python pc_export.py --host pc.example.local --only vms,hosts  # export a subset
  python pc_export.py --host 192.0.2.10 --insecure --raw          # self-signed cert, all fields
"""
from __future__ import annotations

import argparse
import datetime as dt
import getpass
import json
import os
import re
import sys
import time
from typing import Any, Callable, Iterable

try:
    import requests
    import urllib3
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError as exc:  # pragma: no cover
    sys.exit(f"Missing dependency ({exc.name}). Run: pip install -r requirements.txt")


# --------------------------------------------------------------------------- #
# API catalogue
# --------------------------------------------------------------------------- #
# Each entry: sheet name -> definition.
#   v3: "endpoint" is POST /api/nutanix/v3/<endpoint>/list, "kind" goes in the body.
#   v4: "path" is GET /api/<path>.
#   "columns": curated (header, dotted path) pairs for a readable sheet.
#            Fields not listed are still available with --raw.
# GUESS: the catalogue below is built from the public Nutanix API docs. Endpoints that
# a given Prism Central does not have simply show "not available" in the Summary.

V3_APIS: dict[str, dict[str, Any]] = {
    "VMs": {
        "endpoint": "vms", "kind": "vm",
        "columns": [
            ("Name", "spec.name"),
            ("UUID", "metadata.uuid"),
            ("Cluster", "spec.cluster_reference.name"),
            ("Host", "status.resources.host_reference.name"),
            ("Power state", "status.resources.power_state"),
            ("vCPU sockets", "spec.resources.num_sockets"),
            ("vCPU per socket", "spec.resources.num_vcpus_per_socket"),
            ("Memory (MiB)", "spec.resources.memory_size_mib"),
            ("Disk count", "spec.resources.disk_list"),
            ("Disk sizes (MiB)", "spec.resources.disk_list[].disk_size_mib"),
            ("NICs / subnets", "spec.resources.nic_list"),
            ("IP addresses", "status.resources.nic_list[].ip_endpoint_list[].ip"),
            ("Guest OS", "status.resources.guest_tools.nutanix_guest_tools.guest_os_version"),
            ("Machine type", "spec.resources.machine_type"),
            ("Project", "metadata.project_reference.name"),
            ("Owner", "metadata.owner_reference.name"),
            ("Categories", "metadata.categories"),
            ("Description", "spec.description"),
            ("Created", "metadata.creation_time"),
            ("Last updated", "metadata.last_update_time"),
        ],
    },
    "Clusters": {
        "endpoint": "clusters", "kind": "cluster",
        "columns": [
            ("Name", "spec.name"),
            ("UUID", "metadata.uuid"),
            ("AOS version", "status.resources.config.software_map.NOS.version"),
            ("Hypervisor types", "status.resources.nodes.hypervisor_server_list[].type|unique"),
            ("Node count", "status.resources.nodes.hypervisor_server_list"),
            ("External IP", "status.resources.network.external_ip"),
            ("Data services IP", "status.resources.network.external_data_services_ip"),
            ("DNS servers", "status.resources.network.name_server_ip_list"),
            ("NTP servers", "status.resources.network.ntp_server_ip_list"),
            ("Redundancy factor", "status.resources.config.redundancy_factor"),
            ("Operation mode", "status.resources.config.operation_mode"),
            ("Timezone", "status.resources.config.timezone"),
            ("State", "status.state"),
        ],
    },
    "Hosts": {
        "endpoint": "hosts", "kind": "host",
        "columns": [
            ("Name", "status.name"),
            ("UUID", "metadata.uuid"),
            ("Cluster", "status.cluster_reference.name"),
            ("Serial", "status.resources.serial_number"),
            ("Block model", "status.resources.block.block_model"),
            ("Hypervisor", "status.resources.hypervisor.hypervisor_full_name"),
            ("Hypervisor IP", "status.resources.hypervisor.ip"),
            ("CVM IP", "status.resources.controller_vm.ip"),
            ("IPMI IP", "status.resources.ipmi.ip"),
            ("CPU model", "status.resources.cpu_model"),
            ("CPU sockets", "status.resources.num_cpu_sockets"),
            ("CPU cores", "status.resources.num_cpu_cores"),
            ("CPU capacity (Hz)", "status.resources.cpu_capacity_hz"),
            ("Memory (MiB)", "status.resources.memory_capacity_mib"),
            ("VM count", "status.resources.hypervisor.num_vms"),
            ("State", "status.state"),
        ],
    },
    "Subnets": {
        "endpoint": "subnets", "kind": "subnet",
        "columns": [
            ("Name", "spec.name"),
            ("UUID", "metadata.uuid"),
            ("Cluster", "spec.cluster_reference.name"),
            ("Type", "spec.resources.subnet_type"),
            ("VLAN", "spec.resources.vlan_id"),
            ("VPC", "spec.resources.vpc_reference.name"),
            ("Virtual switch", "spec.resources.virtual_switch_uuid"),
            ("Network / prefix", "spec.resources.ip_config.subnet_ip"),
            ("Prefix length", "spec.resources.ip_config.prefix_length"),
            ("Gateway", "spec.resources.ip_config.default_gateway_ip"),
            ("IP pools", "spec.resources.ip_config.pool_list[].range"),
            ("DNS servers", "spec.resources.ip_config.dhcp_options.domain_name_server_list"),
            ("State", "status.state"),
        ],
    },
    "Images": {
        "endpoint": "images", "kind": "image",
        "columns": [
            ("Name", "spec.name"),
            ("UUID", "metadata.uuid"),
            ("Type", "spec.resources.image_type"),
            ("Size (bytes)", "status.resources.size_bytes"),
            ("Source URI", "spec.resources.source_uri"),
            ("Architecture", "spec.resources.architecture"),
            ("Description", "spec.description"),
            ("Created", "metadata.creation_time"),
            ("State", "status.state"),
        ],
    },
    "Projects": {
        "endpoint": "projects", "kind": "project",
        "columns": [
            ("Name", "spec.name"),
            ("UUID", "metadata.uuid"),
            ("Description", "spec.description"),
            ("Subnets", "spec.resources.subnet_reference_list[].name"),
            ("Users", "spec.resources.user_reference_list[].name"),
            ("Default subnet", "spec.resources.default_subnet_reference.name"),
            ("State", "status.state"),
        ],
    },
    "Categories": {
        "endpoint": "categories", "kind": "category",
        "columns": [
            ("Name", "name"),
            ("Description", "description"),
            ("System defined", "system_defined"),
        ],
    },
    "Users": {
        "endpoint": "users", "kind": "user",
        "columns": [
            ("Name", "status.name"),
            ("UUID", "metadata.uuid"),
            ("Type", "status.resources.user_type"),
            ("Display name", "status.resources.display_name"),
            ("Directory", "status.resources.directory_service_user.directory_service_reference.name"),
            ("Projects", "status.resources.projects_reference_list[].name"),
            ("State", "status.state"),
        ],
    },
    "User groups": {
        "endpoint": "user_groups", "kind": "user_group",
        "columns": [
            ("Name", "status.resources.display_name"),
            ("UUID", "metadata.uuid"),
            ("Type", "status.resources.user_group_type"),
            ("Distinguished name", "status.resources.directory_service_user_group.distinguished_name"),
            ("State", "status.state"),
        ],
    },
    "Roles": {
        "endpoint": "roles", "kind": "role",
        "columns": [
            ("Name", "spec.name"),
            ("UUID", "metadata.uuid"),
            ("Description", "spec.description"),
            ("Permissions", "spec.resources.permission_reference_list[].name"),
            ("System defined", "status.is_system_defined"),
        ],
    },
    "Access policies": {"endpoint": "access_control_policies", "kind": "access_control_policy"},
    "Security policies": {"endpoint": "network_security_rules", "kind": "network_security_rule"},
    "VPCs": {"endpoint": "vpcs", "kind": "vpc"},
    "Floating IPs": {"endpoint": "floating_ips", "kind": "floating_ip"},
    "Protection rules": {"endpoint": "protection_rules", "kind": "protection_rule"},
    "Recovery plans": {"endpoint": "recovery_plans", "kind": "recovery_plan"},
    "Availability zones": {"endpoint": "availability_zones", "kind": "availability_zone"},
    "Volume groups": {"endpoint": "volume_groups", "kind": "volume_group"},
    "Directory services": {"endpoint": "directory_services", "kind": "directory_service"},
    "Blueprints": {"endpoint": "blueprints", "kind": "blueprint"},
    "Apps": {"endpoint": "apps", "kind": "app"},
}

# GUESS: v4 namespace versions. Prism Central pc.2024.3 ships v4.0; newer releases add
# v4.1 / v4.2 but keep v4.0 working. Override with --v4-version if needed.
V4_APIS: dict[str, dict[str, Any]] = {
    "VMs": {
        "path": "vmm/{v}/ahv/config/vms",
        "columns": [
            ("Name", "name"),
            ("ExtId", "extId"),
            ("Cluster", "cluster.extId"),
            ("Host", "host.extId"),
            ("Power state", "powerState"),
            ("vCPU sockets", "numSockets"),
            ("Cores per socket", "numCoresPerSocket"),
            ("Memory (bytes)", "memorySizeBytes"),
            ("Disks", "disks"),
            ("NICs", "nics"),
            ("Machine type", "machineType"),
            ("Categories", "categories[].extId"),
            ("Description", "description"),
            ("Created", "createTime"),
            ("Updated", "updateTime"),
        ],
    },
    "Clusters": {
        "path": "clustermgmt/{v}/config/clusters",
        "columns": [
            ("Name", "name"),
            ("ExtId", "extId"),
            ("AOS version", "config.buildInfo.version"),
            ("Hypervisor types", "config.hypervisorTypes"),
            ("Node count", "nodes.numberOfNodes"),
            ("External IP", "network.externalAddress.ipv4.value"),
            ("Data services IP", "network.externalDataServiceIp.ipv4.value"),
            ("DNS servers", "network.nameServerIpList[].ipv4.value"),
            ("NTP servers", "network.ntpServerIpList[].ipv4.value"),
            ("Redundancy factor", "config.redundancyFactor"),
            ("Operation mode", "config.operationMode"),
            ("VM count", "vmCount"),
        ],
    },
    "Hosts": {
        "path": "clustermgmt/{v}/config/hosts",
        "columns": [
            ("Name", "hostName"),
            ("ExtId", "extId"),
            ("Cluster", "cluster.name"),
            ("Serial", "blockSerial"),
            ("Block model", "blockModel"),
            ("Hypervisor", "hypervisor.fullName"),
            ("Hypervisor IP", "hypervisor.externalAddress.ipv4.value"),
            ("CVM IP", "controllerVm.externalAddress.ipv4.value"),
            ("IPMI IP", "ipmi.ip.ipv4.value"),
            ("CPU model", "cpuModel"),
            ("CPU sockets", "numberOfCpuSockets"),
            ("CPU cores", "numberOfCpuCores"),
            ("Memory (bytes)", "memorySizeBytes"),
            ("Maintenance state", "maintenanceState"),
        ],
    },
    "Subnets": {
        "path": "networking/{v}/config/subnets",
        "columns": [
            ("Name", "name"),
            ("ExtId", "extId"),
            ("Type", "subnetType"),
            ("VLAN", "networkId"),
            ("Cluster", "clusterReference"),
            ("VPC", "vpcReference"),
            ("IP config", "ipConfig"),
            ("Description", "description"),
        ],
    },
    "VPCs": {"path": "networking/{v}/config/vpcs"},
    "Floating IPs": {"path": "networking/{v}/config/floating-ips"},
    "Storage containers": {"path": "clustermgmt/{v}/config/storage-containers"},
    "Images": {"path": "vmm/{v}/content/images"},
    "Templates": {"path": "vmm/{v}/content/templates"},
    "Volume groups": {"path": "volumes/{v}/config/volume-groups"},
    "Categories": {"path": "prism/{v}/config/categories"},
    "Users": {"path": "iam/{v}/authn/users"},
    "User groups": {"path": "iam/{v}/authn/user-groups"},
    "Roles": {"path": "iam/{v}/authz/roles"},
    "Auth policies": {"path": "iam/{v}/authz/authorization-policies"},
    "Directory services": {"path": "iam/{v}/authn/directory-services"},
    "Security policies": {"path": "microseg/{v}/config/policies"},
    "Protection policies": {"path": "datapolicies/{v}/config/protection-policies"},
    "Recovery points": {"path": "dataprotection/{v}/config/recovery-points"},
    "Alerts": {"path": "monitoring/{v}/serviceability/alerts"},
    "Licenses": {"path": "licensing/{v}/config/licenses"},
}


# --------------------------------------------------------------------------- #
# HTTP client
# --------------------------------------------------------------------------- #
class PrismClient:
    def __init__(self, host: str, port: int, user: str, password: str,
                 verify: bool | str, timeout: int, scheme: str = "https"):
        self.base = f"{scheme}://{host}:{port}/api"
        self.timeout = timeout
        self.s = requests.Session()
        self.s.auth = (user, password)
        # Passed per request: requests ignores session.verify when REQUESTS_CA_BUNDLE is set.
        self.verify = verify
        self.s.headers.update({"Accept": "application/json", "Content-Type": "application/json"})

    def request(self, method: str, path: str, *, retries: int = 4, **kw) -> requests.Response:
        url = f"{self.base}/{path.lstrip('/')}"
        delay = 2.0
        for attempt in range(retries + 1):
            try:
                r = self.s.request(method, url, timeout=self.timeout, verify=self.verify, **kw)
            except requests.exceptions.SSLError as e:
                raise SystemExit(
                    f"TLS error talking to {url}: {e}\n"
                    "Prism Central often uses a self-signed certificate. Use --ca-bundle <file> "
                    "or, on a trusted network, --insecure.")
            except requests.exceptions.ConnectionError as e:
                if attempt == retries:
                    raise
                print(f"  connection error, retrying in {delay:.0f}s ({e.__class__.__name__})")
                time.sleep(delay); delay *= 2
                continue
            if r.status_code in (429, 502, 503, 504) and attempt < retries:
                wait = float(r.headers.get("Retry-After", delay))
                print(f"  HTTP {r.status_code}, retrying in {wait:.0f}s")
                time.sleep(wait); delay *= 2
                continue
            return r
        return r  # pragma: no cover

    def check_login(self) -> None:
        # v3 users/me works on every PC and needs no special role.
        r = self.request("GET", "nutanix/v3/users/me", retries=1)
        if r.status_code == 401:
            raise SystemExit("Login failed (HTTP 401): check user name and password.")
        if r.status_code >= 400 and r.status_code != 404:
            raise SystemExit(f"Login check failed: HTTP {r.status_code} {r.text[:300]}")


class ApiUnavailable(Exception):
    pass


def _raise_for(r: requests.Response, what: str) -> None:
    if r.status_code in (404, 405, 501):
        raise ApiUnavailable(f"not available (HTTP {r.status_code})")
    if r.status_code == 403:
        raise ApiUnavailable("forbidden for this user (HTTP 403)")
    if r.status_code >= 400:
        msg = r.text[:300].replace("\n", " ")
        raise ApiUnavailable(f"HTTP {r.status_code}: {msg}")


def fetch_v3(c: PrismClient, d: dict, page_size: int, limit: int | None = None,
             progress: Callable[[int, int | None], None] | None = None) -> list[dict]:
    """POST /v3/<endpoint>/list with offset/length paging (max length 500)."""
    out: list[dict] = []
    offset = 0
    total: int | None = None
    while True:
        length = page_size if limit is None else min(page_size, limit - len(out))
        body = {"kind": d["kind"], "length": length, "offset": offset}
        r = c.request("POST", f"nutanix/v3/{d['endpoint']}/list", json=body)
        _raise_for(r, d["endpoint"])
        data = r.json()
        ents = data.get("entities") or []
        meta = data.get("metadata") or {}
        total = meta.get("total_matches", total)
        out.extend(ents)
        if progress:
            progress(len(out), total)
        offset += len(ents)
        if not ents or (total is not None and offset >= total) or (limit and len(out) >= limit):
            break
        if len(ents) < length and total is None:
            break
    return out


def fetch_v4(c: PrismClient, d: dict, version: str, page_size: int, limit: int | None = None,
             progress: Callable[[int, int | None], None] | None = None) -> list[dict]:
    """GET /api/<ns>/<ver>/... with $page/$limit paging (max $limit 100)."""
    out: list[dict] = []
    page = 0
    versions = [v.strip() for v in version.split(",") if v.strip()]
    path = d["path"].format(v=versions[0])
    while True:
        r = c.request("GET", path, params={"$page": page, "$limit": page_size})
        # On the first page, fall back to the next namespace version on 404.
        while page == 0 and r.status_code == 404 and len(versions) > 1:
            versions.pop(0)
            path = d["path"].format(v=versions[0])
            r = c.request("GET", path, params={"$page": page, "$limit": page_size})
        _raise_for(r, path)
        d["_resolved"] = path
        data = r.json()
        ents = data.get("data") or []
        if isinstance(ents, dict):  # some endpoints return one object
            ents = [ents]
        total = (data.get("metadata") or {}).get("totalAvailableResults")
        out.extend(ents)
        if progress:
            progress(len(out), total)
        page += 1
        if not ents or len(ents) < page_size or (total is not None and len(out) >= total) \
                or (limit and len(out) >= limit):
            break
    return out[:limit] if limit else out


# --------------------------------------------------------------------------- #
# Flattening helpers
# --------------------------------------------------------------------------- #
def get_path(obj: Any, path: str) -> Any:
    """Dotted path lookup. 'a.b[].c' maps over a list."""
    parts = path.split(".")
    cur: Any = obj
    for i, p in enumerate(parts):
        if cur is None:
            return None
        if p.endswith("[]"):
            key = p[:-2]
            lst = cur.get(key) if isinstance(cur, dict) else None
            if not isinstance(lst, list):
                return None
            rest = ".".join(parts[i + 1:])
            vals = []
            for item in lst:
                v = get_path(item, rest) if rest else item
                if isinstance(v, list):
                    vals.extend(v)
                elif v is not None:
                    vals.append(v)
            return vals
        cur = cur.get(p) if isinstance(cur, dict) else None
    return cur


def _summarise_item(x: Any) -> str:
    if isinstance(x, dict):
        for k in ("name", "display_name", "displayName", "value", "ip", "extId", "uuid"):
            if k in x and isinstance(x[k], (str, int, float)):
                return str(x[k])
        # references like {"kind": "subnet", "name": ..., "uuid": ...}
        for k in ("subnet_reference", "data_source_reference", "device_properties"):
            if k in x:
                return _summarise_item(x[k])
        return json.dumps(x, separators=(",", ":"), default=str)
    return str(x)


def to_cell(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, bool) or isinstance(v, (int, float)):
        return v
    if isinstance(v, list):
        if not v:
            return None
        if all(not isinstance(i, (dict, list)) for i in v):
            return ", ".join(str(i) for i in v)
        if all(isinstance(i, dict) for i in v):
            parts = [_summarise_item(i) for i in v]
            if not any(p.startswith("{") for p in parts):
                return ", ".join(parts)
        return json.dumps(v, separators=(",", ":"), default=str)
    if isinstance(v, dict):
        # categories map {"Environment": "Prod"} -> "Environment=Prod"
        if v and all(not isinstance(x, (dict, list)) for x in v.values()):
            return "; ".join(f"{k}={x}" for k, x in v.items())
        return json.dumps(v, separators=(",", ":"), default=str)
    return str(v)


def flatten(obj: Any, prefix: str = "", out: dict | None = None, max_depth: int = 6) -> dict:
    out = {} if out is None else out
    if isinstance(obj, dict) and max_depth > 0:
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            # Recurse into nested objects, except tag-like maps (categories) kept as "k=v; k=v".
            if isinstance(v, dict) and v and k not in ("categories", "categories_mapping"):
                flatten(v, key, out, max_depth - 1)
            else:
                out[key] = to_cell(v)
    else:
        out[prefix or "value"] = to_cell(obj)
    return out


def rows_for(entities: list[dict], columns: list[tuple[str, str]] | None, raw: bool) -> tuple[list[str], list[list]]:
    if columns and not raw:
        headers = [h for h, _ in columns]
        rows = []
        for e in entities:
            row = []
            for h, p in columns:
                p, _, mod = p.partition("|")
                v = get_path(e, p)
                if mod == "unique" and isinstance(v, list):
                    v = list(dict.fromkeys(map(str, v)))
                # "Node count" style columns point to a list: count it.
                if h.lower().endswith("count") and isinstance(v, list):
                    v = len(v)
                row.append(to_cell(v))
            rows.append(row)
        return headers, rows
    flat = [flatten(e) for e in entities]
    keys: list[str] = []
    seen = set()
    for f in flat:
        for k in f:
            if k not in seen:
                seen.add(k); keys.append(k)
    # Put identifying columns first
    pri = [k for k in keys if re.search(r"(^|\.)(name|uuid|extId)$", k)]
    pri.sort(key=lambda k: (k.count("."), k))
    keys = pri + [k for k in keys if k not in pri]
    headers = [readable(k) for k in keys]
    return headers, [[f.get(k) for k in keys] for f in flat]


def readable(key: str) -> str:
    # spec.resources.memory_size_mib -> "Resources > Memory size mib"
    parts = [p for p in key.split(".") if p != "resources"] or [key]
    nice = []
    for p in parts:
        p = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", p).replace("_", " ").strip()
        nice.append(p[:1].upper() + p[1:])
    return " > ".join(nice)


# --------------------------------------------------------------------------- #
# Excel writer
# --------------------------------------------------------------------------- #
ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(bold=True, color="FFFFFF")


def clean(v: Any) -> Any:
    if isinstance(v, str):
        v = ILLEGAL.sub("", v)
        if len(v) > 32000:
            v = v[:32000] + " …[truncated]"
    return v


def write_sheet(wb: Workbook, title: str, headers: list[str], rows: list[list]) -> None:
    ws = wb.create_sheet(safe_title(wb, title))
    ws.append(headers)
    for r in rows:
        ws.append([clean(v) for v in r])
    for cell in ws[1]:
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "B2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    for i, h in enumerate(headers, 1):
        sample = [len(str(h))] + [len(str(r[i - 1])) for r in rows[:200] if r[i - 1] is not None]
        ws.column_dimensions[get_column_letter(i)].width = min(max(sample) + 2, 60)


def safe_title(wb: Workbook, title: str) -> str:
    t = re.sub(r"[\[\]:*?/\\]", "-", title)[:31]
    base, n = t, 2
    while t in wb.sheetnames:
        suffix = f" ({n})"; t = base[:31 - len(suffix)] + suffix; n += 1
    return t


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def parse_args(argv: Iterable[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Export Nutanix Prism Central inventory to Excel.")
    p.add_argument("--host", help="Prism Central FQDN or IP (prompted if omitted)")
    p.add_argument("--port", type=int, default=9440)
    p.add_argument("--user", help="User name (prompted if omitted; or env PC_USER)")
    p.add_argument("--api", choices=["v3", "v4"], default="v4",
                   help="API family (default v4; use v3 for Prism Central older than pc.2024.3)")
    p.add_argument("--v4-version", default="v4.0,v4.1,v4.2",
                   help="v4 namespace versions to try in order (default v4.0,v4.1,v4.2)")
    p.add_argument("--list", action="store_true", help="Only list which APIs are available, no export")
    p.add_argument("--only", help="Comma-separated sheet names or endpoints to export, e.g. vms,hosts")
    p.add_argument("--raw", action="store_true", help="Every field as its own column instead of curated columns")
    p.add_argument("--json", action="store_true", help="Also save raw JSON per API next to the workbook")
    p.add_argument("--page-size", type=int, help="Page size (default 500 for v3, 100 for v4)")
    p.add_argument("--max", type=int, help="Max entities per API (handy for a quick test)")
    p.add_argument("--out", help="Output .xlsx path (default prism_export_<host>_<timestamp>.xlsx)")
    p.add_argument("--insecure", action="store_true", help="Do not verify the TLS certificate")
    p.add_argument("--ca-bundle", help="CA bundle file to verify Prism Central's certificate")
    p.add_argument("--timeout", type=int, default=60)
    p.add_argument("--http", action="store_true", help=argparse.SUPPRESS)  # for local testing only
    return p.parse_args(argv)


def select(apis: dict[str, dict], only: str | None) -> dict[str, dict]:
    if not only:
        return apis
    wanted = {w.strip().lower() for w in only.split(",") if w.strip()}
    picked = {}
    for name, d in apis.items():
        keys = {name.lower(), name.lower().replace(" ", "_"),
                str(d.get("endpoint", "")).lower(), str(d.get("kind", "")).lower(),
                str(d.get("path", "")).rsplit("/", 1)[-1].lower()}
        if keys & wanted:
            picked[name] = d
    if not picked:
        raise SystemExit(f"--only matched nothing. Known: {', '.join(apis)}")
    return picked


def main(argv: Iterable[str] | None = None) -> int:
    a = parse_args(argv)
    host = a.host or input("Prism Central host (FQDN or IP): ").strip()
    user = a.user or os.environ.get("PC_USER") or input("User name: ").strip()
    password = os.environ.get("PC_PASSWORD") or getpass.getpass(f"Password for {user}: ")
    verify: bool | str = a.ca_bundle or (not a.insecure)
    if a.insecure:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        print("WARNING: TLS certificate verification is OFF.")

    c = PrismClient(host, a.port, user, password, verify, a.timeout,
                    scheme="http" if a.http else "https")
    print(f"Connecting to {host}:{a.port} as {user} …")
    c.check_login()

    apis = select(V3_APIS if a.api == "v3" else V4_APIS, a.only)
    page_size = a.page_size or (500 if a.api == "v3" else 100)
    page_size = min(page_size, 500 if a.api == "v3" else 100)

    def fetch(d, limit=None, progress=None):
        if a.api == "v3":
            return fetch_v3(c, d, page_size, limit, progress)
        return fetch_v4(c, d, a.v4_version, page_size, limit, progress)

    def label(d):
        return (f"POST /api/nutanix/v3/{d['endpoint']}/list" if a.api == "v3"
                else f"GET /api/{d.get('_resolved') or d['path'].format(v=a.v4_version.split(',')[0])}")

    # ---- discovery only
    if a.list:
        print(f"\nAvailable {a.api} list APIs on {host}:\n")
        for name, d in apis.items():
            try:
                fetch(d, limit=1)
                status = "available"
            except ApiUnavailable as e:
                status = str(e)
            print(f"  {name:<20} {status:<32} {label(d)}")
        return 0

    # ---- export
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    results = []
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out = a.out or f"prism_export_{re.sub(r'[^A-Za-z0-9.-]', '_', host)}_{stamp}.xlsx"
    json_dir = os.path.splitext(out)[0] + "_json"

    for name, d in apis.items():
        print(f"- {name}: ", end="", flush=True)
        def prog(n, total):
            print(f"\r- {name}: {n}{'/' + str(total) if total is not None else ''} ", end="", flush=True)
        try:
            ents = fetch(d, limit=a.max, progress=prog)
        except ApiUnavailable as e:
            print(f"\r- {name}: skipped, {e}")
            results.append((name, label(d), "skipped", str(e), 0))
            continue
        except Exception as e:  # keep going with the other APIs
            print(f"\r- {name}: error, {e}")
            results.append((name, label(d), "error", str(e), 0))
            continue
        headers, rows = rows_for(ents, d.get("columns"), a.raw)
        if not headers:
            headers = ["(no data)"]
        write_sheet(wb, name, headers, rows)
        if a.json:
            os.makedirs(json_dir, exist_ok=True)
            with open(os.path.join(json_dir, f"{name.replace(' ', '_').lower()}.json"), "w") as f:
                json.dump(ents, f, indent=2, default=str)
        print(f"\r- {name}: {len(ents)} rows")
        results.append((name, label(d), "exported", "", len(ents)))

    summary.append(["Prism Central", host])
    summary.append(["Exported by", user])
    summary.append(["Exported at", dt.datetime.now().isoformat(timespec="seconds")])
    summary.append(["API", a.api])
    summary.append([])
    summary.append(["Sheet", "API call", "Status", "Detail", "Rows"])
    hdr = summary.max_row
    for r in results:
        summary.append(list(r))
    for cell in summary[hdr]:
        cell.font = HEADER_FONT; cell.fill = HEADER_FILL
    for row in range(1, 5):
        summary.cell(row, 1).font = Font(bold=True)
    for col, w in zip("ABCDE", (22, 58, 12, 40, 10)):
        summary.column_dimensions[col].width = w

    wb.save(out)
    ok = sum(1 for r in results if r[2] == "exported")
    print(f"\nSaved {out}  ({ok} of {len(results)} APIs exported)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("\nCancelled.")
