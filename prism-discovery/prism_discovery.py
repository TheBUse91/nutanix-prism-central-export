#!/usr/bin/env python3
"""
Prism Central API discovery tool (first version).

Connects to a Nutanix Prism Central instance, checks which v3 and v4 REST
endpoints answer for the supplied account, and records how many entities each
one holds. The result is printed as a table and saved as JSON, which the
Excel export step will read.

Credentials are only taken at runtime (prompt or environment variable); they
are never written to disk or to the output file.

ENDPOINT CATALOG NOTE
---------------------
The endpoint lists below are best guesses from Nutanix public docs and SDKs,
not read from a live Prism Central. Each entry carries a `confidence` field:
  "high"   - widely documented, very likely correct
  "medium" - documented in some versions, may differ by PC release
  "guess"  - plausible path, unverified
Running the tool against your PC is what confirms them: anything that comes
back 404 is either missing on your release or a wrong guess.
"""

from __future__ import annotations

import argparse
import datetime as dt
import getpass
import json
import os
import sys
import time
from dataclasses import dataclass, field, asdict
from typing import Optional

try:
    import requests
except ImportError:  # pragma: no cover
    sys.exit("This tool needs the 'requests' package: pip install requests")


# --------------------------------------------------------------------------
# v3 catalog: POST /api/nutanix/v3/<path>/list  with body {"kind": <kind>}
# (path, kind, confidence)
# --------------------------------------------------------------------------
V3_CATALOG = [
    ("vms", "vm", "high"),
    ("clusters", "cluster", "high"),
    ("hosts", "host", "high"),
    ("subnets", "subnet", "high"),
    ("images", "image", "high"),
    ("projects", "project", "high"),
    ("categories", "category", "high"),
    ("users", "user", "high"),
    ("user_groups", "user_group", "high"),
    ("roles", "role", "high"),
    ("permissions", "permission", "high"),
    ("access_control_policies", "access_control_policy", "high"),
    ("directory_services", "directory_service", "high"),
    ("identity_providers", "identity_provider", "medium"),
    ("network_security_rules", "network_security_rule", "high"),
    ("address_groups", "address_group", "medium"),
    ("service_groups", "service_group", "medium"),
    ("protection_rules", "protection_rule", "medium"),
    ("recovery_plans", "recovery_plan", "medium"),
    ("vm_recovery_points", "vm_recovery_point", "medium"),
    ("availability_zones", "availability_zone", "medium"),
    ("vpcs", "vpc", "medium"),
    ("floating_ips", "floating_ip", "medium"),
    ("routing_policies", "routing_policy", "medium"),
    ("volume_groups", "volume_group", "medium"),
    ("tasks", "task", "medium"),
    ("alerts", "alert", "guess"),
    ("audits", "audit", "guess"),
    ("blueprints", "blueprint", "guess"),        # Self-Service / Calm
    ("apps", "app", "guess"),                    # Self-Service / Calm
    ("marketplace_items", "marketplace_item", "guess"),
]

# --------------------------------------------------------------------------
# v4 catalog: GET /api/<namespace>/<version>/<path>?$limit=1
# (namespace, path, entity label, confidence)
# v4 went GA as "v4.0" in pc.2024.3; newer PCs may also expose v4.1.
# --------------------------------------------------------------------------
V4_CATALOG = [
    ("vmm", "ahv/config/vms", "AHV VMs", "high"),
    ("vmm", "content/images", "Images", "high"),
    ("vmm", "content/templates", "VM templates", "medium"),
    ("clustermgmt", "config/clusters", "Clusters", "high"),
    ("clustermgmt", "config/hosts", "Hosts", "medium"),
    ("clustermgmt", "config/storage-containers", "Storage containers", "high"),
    ("clustermgmt", "config/disks", "Disks", "guess"),
    ("networking", "config/subnets", "Subnets", "high"),
    ("networking", "config/vpcs", "VPCs", "high"),
    ("networking", "config/floating-ips", "Floating IPs", "medium"),
    ("networking", "config/routing-policies", "Routing policies", "guess"),
    ("iam", "authn/users", "Users", "high"),
    ("iam", "authn/user-groups", "User groups", "medium"),
    ("iam", "authn/directory-services", "Directory services", "medium"),
    ("iam", "authz/roles", "Roles", "high"),
    ("iam", "authz/authorization-policies", "Authorization policies", "medium"),
    ("prism", "config/categories", "Categories", "high"),
    ("prism", "config/tasks", "Tasks", "high"),
    ("monitoring", "serviceability/alerts", "Alerts", "medium"),
    ("monitoring", "serviceability/events", "Events", "guess"),
    ("monitoring", "serviceability/audits", "Audits", "guess"),
    ("volumes", "config/volume-groups", "Volume groups", "high"),
    ("datapolicies", "config/protection-policies", "Protection policies", "medium"),
    ("dataprotection", "config/recovery-points", "Recovery points", "medium"),
    ("microseg", "config/policies", "Security policies", "medium"),
    ("microseg", "config/address-groups", "Address groups", "guess"),
    ("microseg", "config/service-groups", "Service groups", "guess"),
    ("lifecycle", "resources/entities", "LCM entities", "medium"),
    ("licensing", "config/licenses", "Licenses", "guess"),
]

DEFAULT_V4_VERSIONS = ["v4.0", "v4.1", "v4.0.b1"]

# --------------------------------------------------------------------------
# Online specs: developers.nutanix.com serves one OpenAPI 3 YAML per v4
# namespace and version at  <spec-base>/<namespace>/versions/<ver>/yaml
# (confirmed for clustermgmt v4.0). Path keys look like
# "/clustermgmt/v4.0/config/clusters" and sit under the server base "/api".
# The namespace list and the version list below are GUESSES: a namespace or
# version that has no spec online is simply skipped.
# --------------------------------------------------------------------------
DEFAULT_SPEC_BASE = "https://developers.nutanix.com/api/v1/namespaces"
DEFAULT_NAMESPACES = [
    "aiops", "clustermgmt", "datapolicies", "dataprotection", "files", "iam",
    "licensing", "lifecycle", "microseg", "monitoring", "networking",
    "objects", "opsmgmt", "prism", "security", "vmm", "volumes",
]
# Tried newest first; the first version the PC actually answers on wins.
DEFAULT_SPEC_VERSIONS = ["v4.2", "v4.1", "v4.0"]


@dataclass
class EndpointResult:
    api: str                    # "v3" or "v4"
    namespace: str              # "nutanix" for v3, v4 namespace otherwise
    entity: str
    method: str
    path: str
    confidence: str
    status: str = "unknown"     # available | forbidden | not_found | error
    http_status: Optional[int] = None
    total: Optional[int] = None
    version: Optional[str] = None
    elapsed_ms: Optional[int] = None
    note: str = ""
    source: str = "catalog"     # catalog | online-spec
    operation_id: str = ""


@dataclass
class DiscoveryReport:
    host: str
    started_at: str
    username: str
    pc_info: dict = field(default_factory=dict)
    endpoints: list = field(default_factory=list)
    spec_log: list = field(default_factory=list)


class PrismClient:
    def __init__(self, host: str, port: int, username: str, password: str,
                 verify, timeout: float):
        self.base = f"https://{host}:{port}"
        self.timeout = timeout
        self.s = requests.Session()
        self.s.auth = (username, password)
        # Passed on every call: a session-level verify is overridden by
        # REQUESTS_CA_BUNDLE / CURL_CA_BUNDLE when those env vars are set.
        self.verify = verify
        self.s.headers.update({"Accept": "application/json",
                               "Content-Type": "application/json"})

    def request(self, method: str, path: str, **kw):
        t0 = time.monotonic()
        r = self.s.request(method, self.base + path, timeout=self.timeout,
                           verify=self.verify, **kw)
        return r, int((time.monotonic() - t0) * 1000)


def classify(code: int) -> str:
    if 200 <= code < 300:
        return "available"
    if code in (401, 403):
        return "forbidden"
    if code == 404:
        return "not_found"
    return "error"


def short_error(r) -> str:
    try:
        body = r.json()
    except ValueError:
        return (r.text or "")[:150].strip()
    # v3 error shape
    msgs = body.get("message_list") if isinstance(body, dict) else None
    if msgs:
        return "; ".join(m.get("message", "") for m in msgs)[:150]
    # v4 error shape
    data = body.get("data") if isinstance(body, dict) else None
    if isinstance(data, dict) and "error" in data:
        err = data["error"]
        if isinstance(err, list) and err:
            return str(err[0].get("message", err[0]))[:150]
    return json.dumps(body)[:150]


def check_auth(c: PrismClient) -> dict:
    """Verify credentials. /users/me is documented on v3 (confidence: high)."""
    r, _ = c.request("GET", "/api/nutanix/v3/users/me")
    if r.status_code == 401:
        return None
    info = {"auth_check_http_status": r.status_code}
    if r.ok:
        me = r.json()
        info["user"] = me.get("status", {}).get("name") or me.get("spec", {}).get("name")
    return info


def probe_v3(c: PrismClient, path: str, kind: str, confidence: str) -> EndpointResult:
    full = f"/api/nutanix/v3/{path}/list"
    res = EndpointResult("v3", "nutanix", path, "POST", full, confidence, version="v3")
    try:
        r, ms = c.request("POST", full, json={"kind": kind, "length": 1, "offset": 0})
    except requests.RequestException as e:
        res.status, res.note = "error", str(e)[:150]
        return res
    res.http_status, res.elapsed_ms, res.status = r.status_code, ms, classify(r.status_code)
    if r.ok:
        try:
            res.total = r.json().get("metadata", {}).get("total_matches")
        except ValueError:
            res.note = "non-JSON response"
    else:
        res.note = short_error(r)
    return res


def probe_v4(c: PrismClient, ns: str, path: str, label: str, confidence: str,
             versions: list[str]) -> EndpointResult:
    """Try each version in order; stop at the first one that is not a 404."""
    res = EndpointResult("v4", ns, label, "GET", "", confidence)
    for ver in versions:
        full = f"/api/{ns}/{ver}/{path}"
        res.path, res.version = full, ver
        try:
            r, ms = _get_with_limit(c, full)
        except requests.RequestException as e:
            res.status, res.note = "error", str(e)[:150]
            return res
        _fill_from_response(res, r, ms)
        if r.status_code == 404:
            continue
        return res
    res.note = f"404 on versions {', '.join(versions)}"
    return res


def _get_with_limit(c: PrismClient, full: str):
    """GET with $limit=1; if the endpoint rejects the parameter (400), retry plain."""
    r, ms = c.request("GET", full, params={"$limit": 1})
    if r.status_code == 400:
        r, ms = c.request("GET", full)
    return r, ms


def _fill_from_response(res: EndpointResult, r, ms: int) -> None:
    res.http_status, res.elapsed_ms, res.status = r.status_code, ms, classify(r.status_code)
    if r.ok:
        try:
            body = r.json()
            md = body.get("metadata", {}) if isinstance(body, dict) else {}
            res.total = (md or {}).get("totalAvailableResults")
        except ValueError:
            res.note = "non-JSON response"
    else:
        res.note = short_error(r)


# ------------------------------- online specs ------------------------------
_SPEC_SITE_DOWN = False

def fetch_spec(ns: str, ver: str, spec_base: str, spec_dir: Optional[str],
               timeout: float, offline: bool) -> Optional[dict]:
    """Return the parsed OpenAPI spec for ns/ver, from spec_dir or online."""
    import yaml  # PyYAML
    cached = os.path.join(spec_dir, f"{ns}_{ver}.yaml") if spec_dir else None
    if cached and os.path.exists(cached):
        with open(cached, encoding="utf-8") as f:
            return yaml.safe_load(f)
    if offline:
        return None
    global _SPEC_SITE_DOWN
    if _SPEC_SITE_DOWN:
        return None
    url = f"{spec_base.rstrip('/')}/{ns}/versions/{ver}/yaml"
    try:
        r = requests.get(url, timeout=timeout)   # normal TLS verification
    except requests.RequestException as e:
        print(f"Cannot download specs from {spec_base}: {e}", file=sys.stderr)
        _SPEC_SITE_DOWN = True                   # don't retry 50 times
        return None
    if r.status_code != 200:
        return None
    try:
        spec = yaml.safe_load(r.text)
    except yaml.YAMLError:
        return None
    if not isinstance(spec, dict) or "paths" not in spec:
        return None
    if cached:
        os.makedirs(spec_dir, exist_ok=True)
        with open(cached, "w", encoding="utf-8") as f:
            f.write(r.text)
    return spec


def list_get_endpoints(spec: dict) -> list[tuple[str, str, str]]:
    """Top-level GET endpoints (no {id} in the path): (path, operationId, tag)."""
    out = []
    for path, item in (spec.get("paths") or {}).items():
        if "{" in path or not isinstance(item, dict) or "get" not in item:
            continue
        op = item["get"] or {}
        tag = (op.get("tags") or [""])[0]
        out.append((path, op.get("operationId", ""), tag))
    return sorted(out)


def discover_online(c: PrismClient, namespaces: list[str], versions: list[str],
                    spec_base: str, spec_dir: Optional[str], offline: bool,
                    log: list) -> list[EndpointResult]:
    results: list[EndpointResult] = []
    for ns in namespaces:
        ns_results: list[EndpointResult] = []
        for ver in versions:
            spec = fetch_spec(ns, ver, spec_base, spec_dir, c.timeout, offline)
            if spec is None:
                log.append({"namespace": ns, "version": ver, "spec": "not found"})
                continue
            eps = list_get_endpoints(spec)
            ns_results = []
            for path, op_id, tag in eps:
                full = "/api" + path if not path.startswith("/api/") else path
                res = EndpointResult("v4", ns, op_id or path.rsplit("/", 1)[-1], "GET",
                                     full, "spec", version=ver,
                                     source="online-spec", operation_id=op_id)
                if tag:
                    res.note = f"tag: {tag}"
                try:
                    r, ms = _get_with_limit(c, full)
                    _fill_from_response(res, r, ms)
                except requests.RequestException as e:
                    res.status, res.note = "error", str(e)[:150]
                ns_results.append(res)
            answered = any(r.status != "not_found" for r in ns_results)
            log.append({"namespace": ns, "version": ver, "spec": "found",
                        "endpoints": len(eps), "pc_answers": answered})
            if answered:
                break       # newest version the PC supports for this namespace
        results.extend(ns_results)
    return results


def print_table(results: list[EndpointResult]) -> None:
    rows = [("API", "Namespace", "Entity", "Status", "HTTP", "Total", "Conf.", "Path")]
    for e in results:
        rows.append((e.api, e.namespace, e.entity, e.status,
                     str(e.http_status or "-"),
                     "-" if e.total is None else str(e.total),
                     e.confidence, e.path))
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    for i, r in enumerate(rows):
        print("  ".join(v.ljust(widths[j]) for j, v in enumerate(r)))
        if i == 0:
            print("  ".join("-" * w for w in widths))
    counts = {}
    for e in results:
        counts[e.status] = counts.get(e.status, 0) + 1
    print("\nSummary: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Discover which Prism Central v3/v4 APIs are reachable.")
    p.add_argument("--host", required=True, help="Prism Central IP or FQDN")
    p.add_argument("--port", type=int, default=9440)
    p.add_argument("--username", "-u", help="PC username (prompted if omitted)")
    p.add_argument("--password-env", default="PRISM_PASSWORD",
                   help="Env var to read the password from (default PRISM_PASSWORD); prompted if unset")
    tls = p.add_mutually_exclusive_group()
    tls.add_argument("--ca-bundle", help="Path to a CA bundle to verify the PC certificate")
    tls.add_argument("--insecure", action="store_true",
                     help="Skip TLS verification (self-signed certs). Use only on trusted networks.")
    p.add_argument("--api", choices=["v3", "v4", "both"], default="both")
    p.add_argument("--v4-versions", default=",".join(DEFAULT_V4_VERSIONS),
                   help="Comma-separated v4 versions to try in order (default %(default)s)")
    p.add_argument("--source", choices=["online", "catalog"], default="online",
                   help="v4 endpoint list: 'online' reads the OpenAPI specs from developers.nutanix.com "
                        "(falls back to the built-in catalog if none can be fetched); 'catalog' uses the built-in list")
    p.add_argument("--spec-base", default=DEFAULT_SPEC_BASE, help="Base URL of the v4 spec site")
    p.add_argument("--spec-dir", default="specs",
                   help="Folder to cache downloaded specs; specs already there are used without downloading")
    p.add_argument("--offline", action="store_true",
                   help="Do not download specs; use only those already in --spec-dir")
    p.add_argument("--namespaces", default=",".join(DEFAULT_NAMESPACES),
                   help="Comma-separated v4 namespaces to read specs for")
    p.add_argument("--spec-versions", default=",".join(DEFAULT_SPEC_VERSIONS),
                   help="Comma-separated v4 versions to try, newest first (default %(default)s)")
    p.add_argument("--timeout", type=float, default=20.0)
    p.add_argument("--output", "-o", default="prism_discovery.json", help="JSON output file")
    return p.parse_args(argv)


def main(argv=None) -> int:
    a = parse_args(argv)
    username = a.username or input("Prism Central username: ")
    password = os.environ.get(a.password_env) or getpass.getpass(f"Password for {username}: ")

    verify = a.ca_bundle if a.ca_bundle else (not a.insecure)
    if a.insecure:
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        print("WARNING: TLS verification is off.", file=sys.stderr)

    c = PrismClient(a.host, a.port, username, password, verify, a.timeout)
    report = DiscoveryReport(host=a.host, username=username,
                             started_at=dt.datetime.now(dt.timezone.utc).isoformat())
    try:
        info = check_auth(c)
    except requests.exceptions.SSLError:
        print("TLS verification failed. Pass --ca-bundle <file>, or --insecure for a self-signed lab PC.",
              file=sys.stderr)
        return 3
    except requests.RequestException as e:
        print(f"Cannot reach {c.base}: {e}", file=sys.stderr)
        return 4
    if info is None:
        print("Authentication failed (401). Check the username and password.", file=sys.stderr)
        return 2
    report.pc_info = info

    results: list[EndpointResult] = []
    if a.api in ("v3", "both"):
        for path, kind, conf in V3_CATALOG:
            results.append(probe_v3(c, path, kind, conf))
    if a.api in ("v4", "both"):
        v4_results: list[EndpointResult] = []
        if a.source == "online":
            split = lambda x: [v.strip() for v in x.split(",") if v.strip()]
            print("Reading v4 specs" + (" (offline)" if a.offline else f" from {a.spec_base}") + " ...")
            v4_results = discover_online(c, split(a.namespaces), split(a.spec_versions),
                                         a.spec_base, a.spec_dir, a.offline, report.spec_log)
            if not v4_results:
                print("No v4 spec could be read; using the built-in catalog instead.", file=sys.stderr)
        if not v4_results:
            versions = [v.strip() for v in a.v4_versions.split(",") if v.strip()]
            for ns, path, label, conf in V4_CATALOG:
                v4_results.append(probe_v4(c, ns, path, label, conf, versions))
        results.extend(v4_results)

    report.endpoints = [asdict(r) for r in results]
    print_table(results)
    with open(a.output, "w", encoding="utf-8") as f:
        json.dump(asdict(report), f, indent=2)
    print(f"\nSaved {len(results)} endpoint results to {a.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
