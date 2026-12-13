# 06 – Glossary

| Term | Meaning |
|---|---|
| **AHV** | Nutanix's own hypervisor (the software that runs virtual machines). |
| **API** | A way for a program to ask another program for data. See [03 – Key concepts](03-concepts.md). |
| **argparse** | The Python library that reads command-line options like `--host`. |
| **Basic authentication** | Sending user name and password with each HTTP request (protected by HTTPS). |
| **Batch file (`.bat`)** | A text file listing Windows commands, run one after the other. |
| **CA bundle** | A file with the certificate(s) of a certificate authority, used to check a server's certificate. |
| **Certificate (TLS)** | A digital ID card that proves a server is who it claims to be. |
| **Cluster** | A group of Nutanix servers (hosts) working together. |
| **Endpoint** | One API address, e.g. `/api/vmm/v4.0/ahv/config/vms`. |
| **Environment variable** | A named value Windows gives to a program, e.g. `PC_PASSWORD`. Set with `set NAME=value` in `cmd`. |
| **extId / uuid** | Unique identifier of an object in the v4 / v3 APIs. |
| **FQDN** | Fully qualified domain name, e.g. `pc.example.local`. |
| **GitHub Actions** | GitHub's service that runs scripts (here: builds the `.exe`) on GitHub's machines. |
| **GiB (Go)** | 1024³ bytes. *Go* is the French abbreviation used in the sheets. |
| **Host** (*Hôte*) | One physical server in a cluster. |
| **HTTP / HTTPS** | The protocol of the web; HTTPS is the encrypted version. |
| **HTTP status code** | The number in an answer that says how it went (200 OK, 404 not found…). |
| **JSON** | A text format for structured data, used by the API. |
| **Namespace (v4)** | A group of v4 APIs for one area: `vmm`, `clustermgmt`, `networking`, `iam`… |
| **OpenAPI spec** | An official file (YAML) that describes every endpoint of an API. |
| **openpyxl** | The Python library that writes Excel files. |
| **Paging** | Getting a long list in several smaller pieces (pages). |
| **PATH** | The list of folders where Windows looks for programs such as `python`. |
| **pip** | The tool that installs Python libraries. |
| **ppm** | Parts per million; 10,000 ppm = 1 %. |
| **Prism Central** | Nutanix's central management console for several clusters. |
| **PySide6 / Qt** | Qt is a toolkit for desktop windows (buttons, lists, check boxes); PySide6 is how Python uses it. It draws PrismTool's window. |
| **PyInstaller** | The tool that packs Python scripts and Python itself into one `.exe`. |
| **PyYAML** | The Python library that reads YAML files. |
| **requests** | The Python library that sends HTTP requests. |
| **REST** | A common style of web API: URLs for things, HTTP methods for actions. |
| **Self-signed certificate** | A certificate the server made for itself; not trusted by default. |
| **Thread** | A second line of work inside the same program. The window runs each action in a thread so it never freezes. |
| **Virtual environment (`.venv`)** | A private copy of Python for one project, so its libraries don't mix with others. |
| **VM** | Virtual machine. |
| **YAML** | A text format, easier to read than JSON, used for the OpenAPI specs. |
