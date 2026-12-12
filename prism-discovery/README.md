# Prism Central API discovery (v1)

> Beginner-friendly documentation for the whole project is in [../docs](../docs/) and the [main README](../README.md).

Checks which Prism Central v3 and v4 REST endpoints answer for your account and
how many entities each holds. Output: a console table and a JSON file that the
Excel export step will read.

## Run

    pip install -r requirements.txt
    python prism_discovery.py --host <pc-ip-or-fqdn> -u <username> --insecure

The password is prompted (or read from the `PRISM_PASSWORD` env var). It is never saved.
Use `--ca-bundle <file>` instead of `--insecure` if your PC has a trusted certificate.

Options: `--api v3|v4|both`, `--port 9440`, `-o prism_discovery.json`, `--timeout 20`.

## How the v4 list is built

By default (`--source online`) the tool downloads the official OpenAPI spec of
each v4 namespace from developers.nutanix.com, keeps every top-level GET
endpoint, and checks each one on your PC. For each namespace it tries v4.2,
then v4.1, then v4.0, and keeps the newest version your PC answers on.
Downloaded specs are cached in `specs/`; `--offline` reuses them without
internet. If no spec can be downloaded, it falls back to a built-in list.

`--source catalog` uses only the built-in list. Other options:
`--namespaces`, `--spec-versions`, `--spec-dir`, `--spec-base`.

Exit codes: 0 ok, 2 wrong credentials, 3 TLS error, 4 PC unreachable.

## Status meanings

- available: 2xx, endpoint works for this account
- forbidden: 401/403, endpoint exists but the account lacks rights
- not_found: 404, not on this PC release, or the path guess is wrong
- error: anything else (see `note`)

The endpoint catalog is a best guess from public docs. Each entry has a
`confidence` of high / medium / guess. A real run is what confirms them.
