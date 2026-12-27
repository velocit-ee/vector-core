# Velocitee Core

[![CI](https://github.com/velocit-ee/vector-core/actions/workflows/ci.yml/badge.svg)](https://github.com/velocit-ee/vector-core/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)

The open-source engines behind [Velocitee](https://velocit.ee). They take a
computer from bare metal to an installed, networked machine, one engine at a
time. Apache 2.0.

Pre-release (0.6.0). Use machines you can afford to wipe.

## Engines

<!-- ENGINE-STATUS:BEGIN region=engine-table -->
| Engine  | Phase | Status  | Description |
|---------|:-----:|---------|-------------|
| **VME** | 1     | Alpha   | Installs Proxmox VE or Ubuntu Server over the network, unattended. Backends: `builtin` seed stack, `maas`, or `gateway` (a Velocitee Gateway on the site's router). |
| **VNE** | 2     | Alpha   | Builds an OPNsense VM on Proxmox with VLANs, DHCP, DNS and a firewall, then checks it works. `vne join` maps an existing network, read-only. |
| VSE     | 3     | Planned | Services: deploys the software a site needs onto the installed machines. Not implemented. |
| VLE     | 4     | Planned | Lifecycle: updates, backups, drift detection and repair. Not implemented. |
<!-- ENGINE-STATUS:END region=engine-table -->

- **VME, Velocitee Metal Engine.** Network-boots a machine and installs Proxmox VE
  or Ubuntu Server unattended. Backends: `builtin` (a seed stack of dnsmasq,
  nginx and iPXE on a laptop or Pi), `maas` (an existing Canonical MAAS) and
  `gateway` (a [Velocitee Gateway](https://github.com/velocit-ee/vector-gateway)
  on the site's router).
- **VNE, Velocitee Network Engine.** `vne deploy` builds an OPNsense VM on Proxmox
  with VLANs, DHCP, DNS and a firewall, then checks it works. `vne join` maps a
  network you already have, read-only.
- **VSE, Services** and **VLE, Lifecycle** are planned and not implemented.

Each engine writes a JSON handoff manifest. The next engine reads it, so you
can start or stop at any engine.

## Install

On a Ubuntu 22.04+ or Debian 12+ machine:

```bash
curl -fsSL https://raw.githubusercontent.com/velocit-ee/vector-core/main/vme/install.sh | bash
cd ~/vme/vme
vme setup       # wizard, writes vme-config.yml
vme preflight   # checks the seed machine
vme deploy      # then power on the target
```

The installer adds Docker and Python, clones this repository to `~/vme`, and
installs the `vme` and `vne` commands. The full walkthrough is the
[setup guide](https://docs.velocit.ee/vme/getting-started/).

To set up the network on a Proxmox host VME installed:

```bash
vne deploy --config velocitee.yml --manifest ~/vme/vme/manifests/output/<file>.json
```

See [VNE getting started](https://docs.velocit.ee/vne/getting-started/) for
the credentials and `velocitee.yml` it needs.

## Commands

| Command | What it does |
|---------|--------------|
| `vme` | Metal: `setup`, `preflight`, `deploy`, `status`, `reset`, `images` |
| `vne` | Network: `setup`, `deploy`, `join` |
| `velocitee-discover` | Scans the local network (ARP, mDNS, SSDP, TCP) |

Services and Lifecycle have no commands yet.

## Layout

| Folder | What it holds |
|--------|---------------|
| `vme/` | Metal: CLI, backends (`builtin`, `maas`, `gateway`), seed stack, OS targets |
| `vne/` | Network: CLI, `velocitee.yml` models, renderers and their Proxmox and OPNsense clients |
| `shared/` | Used by both: the handoff manifest schema, CLI helpers, logging, retries, network discovery |
| `tools/` | Renders the engine status tables from `engines.json` |

## Develop

Python 3.11 or newer.

```bash
git clone https://github.com/velocit-ee/vector-core.git
cd vector-core
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
pytest
ruff check .
```

## Docs

- [docs.velocit.ee](https://docs.velocit.ee): guides and reference
- [ROADMAP.md](ROADMAP.md): what comes next
- [CHANGELOG.md](CHANGELOG.md): what changed

## License

Apache 2.0, see [LICENSE](LICENSE). Contributions are covered by the
[Contributor License Agreement](CLA.md); see [CONTRIBUTING.md](CONTRIBUTING.md).
