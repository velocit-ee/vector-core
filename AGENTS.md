# AGENTS.md — Velocitee Engineering Standards

Shared instructions for every AI agent (Claude, Gemini, Duet, local agents) and human contributor working in `velocit-ee`. `CLAUDE.md` symlinks here.

## 1. Brand & Naming
- The brand and product name is strictly **Velocitee** (`velocit.ee`).
- **Drop `"Vector"`** and **drop `"Four Engines"`** (`VME`/`VNE`/`VSE`/`VLE`) in all new code, docs, and UI.
- One unified CLI (`velocitee`) with consistent verbs across deployments.

## 2. Organization & Repo Boundaries (3 Active Repos)
- **`velocit-ee/gateway`** (Rust, static `musl` binary) — Stage-1 hardware admission, `nftables` quarantine, signed single-use HMAC claims, PXE/iPXE boot, and SHA-256 audit chain for OpenWrt routers and Linux edge hardware.
- **`velocit-ee/core`** (Python, Open Source) — Clean single-config (`velocitee.yaml`) orchestrator turning laptops, Pis, or servers into portable seeds and composing thin adapters over upstream tools (`Podman Quadlets` / `Compose`, `OpenTofu`, `Ansible`, `restic`, `systemd`). **Never fork upstream tools.**
- **`velocit-ee/web`** — `velocit.ee` marketing & documentation site describing **only what works today**.

## 3. Architecture Rules
- **Networking has strictly 2 modes:** `join` (non-destructively join an existing network/router without fighting DHCP/NAT) and `create` (create a managed network—virtualized on Proxmox today, physical switch/router drivers later).
- **Non-destructive Gateway rules:** Own `nftables` table only (never edit `fw4`/`/etc/config/firewall`), single scoped `dnsmasq` drop-in with `tag:!ipxe` loop guard, high ports only (`:8088`/`:3000`), and zero-trace uninstall.
- **Config discipline:** Small root `velocitee.yaml` + split override files + raw upstream escape hatches; strictly 2-level precedence (`preset default` → `site override`).
- **Secrets:** Never store raw secrets in `velocitee.yaml` or send secrets over cleartext PXE/TFTP/HTTP boot. Reference secrets via `${secret:...}` (gitignored `0600` `.env` or `SOPS + age`) and inject only post-boot over authenticated SSH via stdin / `0600` files / `systemd` `LoadCredential`.

## 4. Anti-Slop & Git Hygiene
- **Zero slop on `main`:** No stub files, empty placeholder directories, dead renderers, or untested code. Keep planned phases in `ROADMAP.md` until implemented and tested.
- **Verify before finishing:** Run tests and linters (`cargo test && cargo clippy --all-targets -- -D warnings` in `gateway`; `pytest` + `ruff` in `core`) before declaring done.
- **Clean git state:** Work on small, descriptive non-main branches, leave `git status` clean, never force-push, and include `Co-Authored-By:` trailers for every AI model involved.
