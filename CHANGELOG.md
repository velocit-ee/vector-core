# Changelog

All notable changes to Velocitee Core are documented here.
Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Added
- **VME `gateway` backend.** `backend: gateway` installs a machine from a Vector Gateway on the site's OpenWrt router: discover, quarantine, operator claim, network boot, install. No seed machine needed. The router only does this first step; VNE, VSE and VLE continue from the installed machine. See `vme/backends/gateway.py`.

### Changed
- **"Vector" is retired as a name.** The engines are the Velocitee Metal, Network, Services and Lifecycle Engines (still VME, VNE, VSE, VLE), and the router backend is Velocitee Gateway.
- **VNE owns its code.** The renderer framework, the renderers, and the Proxmox and OPNsense clients moved from `shared/` to `vne/`; the `velocitee.yml` models moved from `shared/schema.py` to `vne/intent.py`. `shared/` keeps the manifest schema, CLI helpers, logging, retries and discovery.
- `vne deploy` and `vne join` no longer suggest a `vse deploy` command that doesn't exist.

### Removed
- **The `vector` and `velocitee` commands.** Use `vme` and `vne`. The placeholder `services` and `lifecycle` subcommands went with them.
- **The Telia hackathon prototype** (`vector/telia`, including Prism). It is kept at the git tag `archive/telia-prototype`.

### Engines
<!-- ENGINE-STATUS:BEGIN region=engine-table-unreleased -->
| Engine  | Phase | Status  |
|---------|:-----:|---------|
| **VME** | 1     | Alpha   |
| **VNE** | 2     | Alpha   |
| VSE     | 3     | Planned |
| VLE     | 4     | Planned |
<!-- ENGINE-STATUS:END region=engine-table-unreleased -->

---

## [0.6.0] — 2026-10-22

### Added
- **`vector` command** (also `velocitee`). `vector metal` runs VME, `vector network` runs VNE, plus `vector status`, `vector discover` and `vector run <engine>`.
- **Placeholder `vector services` and `vector lifecycle` commands.** `services deploy` and `lifecycle drift` print fixed text and change nothing; `lifecycle audit` and `lifecycle telemetry` read a Vector Gateway's API. They will be replaced when VSE and VLE exist.
- Tests for the `vector` command (`shared/tests/test_vector_cli.py`).

### Changed
- Engine names now start with Vector: Vector Metal Engine (VME), Vector Network Engine (VNE), Vector Services Engine (VSE), Vector Lifecycle Engine (VLE).

---

## [0.5.0] — 2026-10-15

### Added
- **Prism prototype** in `vector/telia/target/prism`, built for a hackathon challenge. A systemd service that removes personal data (names, card numbers, IBANs, Estonian, Finnish and Swedish ID numbers, amounts) from text before it is sent to a language model, with an OpenAI-style `/v1/chat/completions` proxy, an MCP endpoint and signed receipts. Not part of the engine pipeline.

### Changed
- The Python router code moved out. The router side is now Vector Gateway, a separate Rust program.

---

## [0.4.0] — 2026-08-31

### Fixed
- **Proxmox Password Security:** Proxmox targets no longer ship a default `changeme` root password; answer files require `target.password_hash` with preflight verification.
- **Secure Image Downloads:** ISO checksums are always verified over HTTPS before caching; unverified images abort immediately.
- **State File Permissions:** Renderer state files containing OPNsense API credentials are restricted to `0600` permissions.
- **Single Installable Distribution:** Root `pyproject.toml` packages `shared` + `vme` + `vne` as a unified distribution (`pip install -e .`), eliminating legacy PYTHONPATH wrappers.

### Added
- **Canonical MAAS Backend for VME:** Support for delegating bare-metal provisioning to existing Canonical MAAS controllers (`backend: maas`).
- **Nmap Service Enrichment:** Subprocess nmap probe (`shared/discovery/nmap_probe.py`) for OS fingerprinting and service detection.
- **Resilience & Retries:** `shared._retry` module using tenacity for exponential backoff on transient 5xx API errors across Proxmox, OPNsense, and MAAS.
- **Engine status from one file:** `engines.json` drives every engine status table, rendered by `tools/render_engine_status.py`.

---

## [0.3.0] — 2026-07-19

### Added
- **VNE Path B (`vne join`):** Non-invasive network topology discovery and router identification for existing infrastructure.
- **Router Adapters:** Pluggable router adapters for OPNsense and unmanaged gateways.
- **`velocitee-discover`:** a command for local subnet ARP/mDNS/SSDP and TCP connect scanning.

### Changed
- **Relicense to Apache 2.0:** All engines relicensed from AGPL v3 to the permissive [Apache License, Version 2.0](LICENSE).
- **Contributor License Agreement (CLA):** Updated to v2.0 with explicit patent grants.

---

## [0.2.0] — 2026-06-15

### Added
- **Vector Network Engine (VNE) Initial Implementation:** Declarative network intent parsing (`velocitee.yml`) to provision OPNsense VMs, VLANs, DHCP, DNS, and firewall rules on Proxmox VE.
- **Dual Provisioner Backends:** `velocitee-native` (direct REST driver with resumable state) and `opentofu+ansible` (HCL generation with Ansible playbooks).
- **Verification Gate:** Automated post-deployment checks verifying API reachability, DNS resolution, and egress connectivity before emitting handoff manifests.
- **Manifest Pipeline:** Inter-engine handoff manifest contracts validated via JSON Schema.

---

## [0.1.0] — 2026-04-24

### Added
- **Vector Metal Engine (VME) Initial Public Release:** Containerized seed stack (dnsmasq, nginx, iPXE) for unattended PXE network booting of bare-metal hardware.
- **Unattended OS Installers:** Support for Proxmox VE and Ubuntu Server autoinstall via cloud-init.
- **Guided Setup Wizard:** Interactive `vme setup` detecting network interfaces and generating configuration.
- **Shared CLI Framework:** Typer-based CLI utilities with clean error handling and suggested command correction.
