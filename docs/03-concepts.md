# 03 – Key concepts

The few ideas you need to understand what the code does. No prior knowledge assumed.

## What is an API?

An **API** (Application Programming Interface) is a way for one program to ask another program
for information. Prism Central has a **web interface** for humans and a **REST API** for programs.
This tool uses the REST API.

A **REST API** works like a website, but answers with data instead of web pages:

- The tool sends an **HTTP request** to an address (a **URL**), for example
  `https://pc.example.local:9440/api/vmm/v4.0/ahv/config/vms`
  ("give me the list of VMs").
- Prism Central sends back a **response** with a **status code** and some data.

Each address is called an **endpoint**.

## HTTP methods and status codes

The **method** says what kind of request it is. This tool uses only two:

- **GET**: "read this" (used by the v4 APIs);
- **POST**: "here is a question, answer it" (used by the v3 APIs to send search criteria).

Neither changes anything on Prism Central here: both only *read*.

The **status code** is a number that says how it went:

| Code | Meaning | What the tool does |
|---|---|---|
| 200 | OK | Reads the data |
| 400 | Bad request (a parameter is not accepted) | Retries without that parameter when it can |
| 401 | Not authenticated (wrong user or password) | Stops and says so |
| 403 | Forbidden (your account lacks the right) | Skips this API |
| 404 | Not found (this API does not exist on this version) | Tries another version, else skips |
| 429, 502, 503, 504 | Too busy / temporarily unavailable | Waits and retries (up to 4 times) |

## JSON

Prism Central answers in **JSON**, a text format for structured data. Example (simplified):

```json
{
  "data": [
    { "name": "web-01", "powerState": "ON", "numSockets": 2,
      "cluster": { "extId": "0005a1b2-..." } },
    { "name": "db-01",  "powerState": "OFF", "numSockets": 4,
      "cluster": { "extId": "0005a1b2-..." } }
  ],
  "metadata": { "totalAvailableResults": 2 }
}
```

- `{ ... }` is an **object**: a set of `"key": value` pairs.
- `[ ... ]` is a **list**.
- Values can be text, numbers, `true`/`false`, or other objects and lists (**nested** data).

Excel needs flat rows and columns, so the code **flattens** this: `cluster.extId` becomes a column
named *Cluster > Ext Id*. The **dotted path** `cluster.extId` means "inside `cluster`, take
`extId`". A path with `[]`, like `disks[].diskSizeBytes`, means "for every item of the `disks`
list, take `diskSizeBytes`".

## Paging

Prism Central never sends thousands of objects at once. It sends them in **pages**:

- **v4**: `?$page=0&$limit=100` gives objects 1 to 100, `$page=1` the next 100, and so on.
  The maximum `$limit` is 100.
- **v3**: a POST body `{"offset": 0, "length": 500}` gives objects 1 to 500, then `offset` 500…
  The maximum `length` is 500.

The code asks page after page until a page comes back short or empty, or until it has the total
announced by Prism Central.

## API v3 and API v4

Prism Central has two generations of API:

| | v3 (older) | v4 (current) |
|---|---|---|
| Since | long ago | Prism Central pc.2024.3 (generally available) |
| Address | `/api/nutanix/v3/<kind>s/list` | `/api/<namespace>/<version>/<path>` |
| Method to list | POST with a JSON body | GET with `$page` / `$limit` |
| Identifier | `uuid` | `extId` |
| Field names | `snake_case` (e.g. `power_state`) | `camelCase` (e.g. `powerState`) |

v4 is split into **namespaces**, one per area: `vmm` (virtual machines), `clustermgmt` (clusters,
hosts, statistics), `networking`, `iam` (users, roles), `prism`, `microseg` (security policies),
`dataprotection`, `datapolicies`, `licensing`, `monitoring`… Each namespace has its own
**version**: `v4.0`, `v4.1`, `v4.2`. Not every Prism Central has every version, so the code tries
them in order and keeps the first one that answers.

## Authentication

The tool uses **HTTP Basic authentication**: the user name and password are sent with each
request, protected by the encrypted HTTPS connection. The code first calls
`/api/nutanix/v3/users/me` ("who am I?") to check the password before doing anything else.

## HTTPS and certificates

`https://` means the connection is **encrypted**. To prove it is really talking to *your*
Prism Central, the program checks its **certificate**. Out of the box, Prism Central uses a
**self-signed** certificate that Windows does not trust, so the check fails. Two choices:

- `--ca-bundle file.pem`: give the tool the certificate of your own certificate authority (safest);
- `--insecure`: skip the check (fine on a network you trust; the connection is still encrypted).

## Statistics: ppm, Hz and bytes

The v4 statistics APIs return lists of `{timestamp, value}` points. Units:

- **ppm** (parts per million): 1,000,000 ppm = 100 %. The code divides by 10,000 to get a percent.
- **Hz**: CPU frequency. The code divides by 10⁹ to get GHz.
- **bytes**: the code divides by 1024³ to get GiB (shown as *Go* in the French sheets).

Each request gives a time window (`$startTime`, `$endTime`), a step (`$samplingInterval`, in
seconds) and a summary type (`$statType`: `AVG` = average, `MAX` = peak). The tool asks twice per
item, once for averages and once for peaks.

## Python in five lines

Enough to read the code:

- `def name(...):` defines a **function**, a named block of code.
- `class Name:` defines a **class**, a kind of object that holds data and functions (**methods**).
- `import x` loads a **module** (another Python file or a library).
- `dict` = a JSON-like object (`{"key": value}`), `list` = a list (`[a, b]`).
- `try: ... except X: ...` = "try this; if error X happens, do that instead".

Next: [04 – The code explained](04-code-explained.md).
