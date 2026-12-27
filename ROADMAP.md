# Roadmap

Core is at 0.6.0. Version 1.0.0 ships when all four engines are stable.
Before 1.0, minor releases can change config keys, manifest fields and
commands; breaking changes are listed in the [changelog](CHANGELOG.md).

## Where things stand

| Engine | Status | Notes |
|--------|--------|-------|
| VME, metal | Alpha | `builtin`, `maas` and `gateway` backends. Ubuntu is tested end to end on real hardware. |
| VNE, network | Alpha | `vne deploy` (OPNsense on Proxmox) and `vne join` (read-only). |
| VSE, services | Planned | Not started. |
| VLE, lifecycle | Planned | Not started. |

## Next

### 0.7.0: Services (VSE)

- A `vse/` package, like `vme/` and `vne/`.
- A services block in `velocitee.yml`, validated like the `vne:` block.
- Deploy and update containerised services on a machine VNE has set up.
- A `vse` command, like `vme` and `vne`.
- Tests in `vse/tests/`.

### 0.8.0: Lifecycle (VLE)

- A `vle/` package.
- Drift detection: compare `velocitee.yml` with live Proxmox, OPNsense and
  service state.
- `vle repair` for drift VLE knows how to fix.
- Works the same whichever Metal backend installed the machine; it does not
  depend on Velocitee Gateway.
- Send events to syslog.

### 0.9.0: Release candidate

- One run from bare metal through all four engines with no manual steps.
- Starting at any engine (join mode and existing hosts) works and is tested.
- Freeze the manifest and `velocitee.yml` schemas.

### 1.0.0

- All four engines marked Stable in `engines.json`.
- Commands and manifest formats stay compatible within 1.x.
- Complete docs at [docs.velocit.ee](https://docs.velocit.ee).

## Release names

Releases have tree names. Core 1.0.0 is "Arolla". Velocitee Gateway 1.0.0 is
"Alder".
