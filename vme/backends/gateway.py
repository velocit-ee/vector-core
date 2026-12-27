"""Gateway backend — install a machine from a Vector Gateway on the site's router.

`builtin` runs a seed stack on a laptop or Pi. `maas` drives a MAAS server. This
backend drives a **Vector Gateway**: a small static binary that runs on an
OpenWrt router that is already at the site. The router finds the new machine,
holds it in quarantine until an operator approves it, network-boots it,
installs the OS and reports back. No seed machine and no USB stick.

Scope. The router is stage zero. It has about 200 MB of RAM and no container
runtime, so it does not deploy services, configure networks or run a
hypervisor. When this backend returns, the machine has an OS and an SSH key;
VNE, VSE and VLE take it from there through the handoff manifest.

Manifest. Like the other backends, this one does not write the manifest. It
returns a `BackendResult` and the VME CLI builds the manifest, so the schema
lives in one place. The gateway reports a plain provisioning result
(`GET /api/v1/result`) rather than a manifest for the same reason.

## Configuration

    backend: gateway
    gateway:
      url: "http://192.168.8.1:8088"     # or VECTOR_GATEWAY_URL
      token_file: "/path/to/operator.token"   # or VECTOR_OPERATOR_TOKEN
      # mode: disk-install                # or liveboot; default is the target's own
      # services: [prism]                 # handed on in the manifest, not deployed here
      # reset_first: false                # reset a finished/failed run before claiming
      # timeout_minutes: 60
      # poll_seconds: 5
    target:
      os: ubuntu-server                    # VME OS slug; the gateway understands it
      mac: "3c:2c:30:98:b0:91"             # optional if the gateway already has a target
      ssh_public_key: "ssh-ed25519 AAAA..."

The operator token is read from the environment or a file. Putting it in
`vme-config.yml` is not supported, because config files get committed.

## Known limits (gateway side)

  - One machine at a time per gateway.
  - Quarantine only drops traffic leaving the router's WAN interface.
  - The cloud-init file the gateway serves is static: `target.ssh_public_key`
    is recorded in the result but not yet injected into the installed OS.
  - Secure Boot machines will not network-boot.
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import requests

from shared._retry import TransientAPIError, transient_retry
from shared.cli import fatal

from .base import Backend, BackendResult

_UNASSIGNED_MAC = "00:00:00:00:00:00"
_DEFAULT_TIMEOUT_MIN = 60
_DEFAULT_POLL_SECONDS = 5.0
# Consecutive failed polls tolerated before giving up. The router can drop off
# the network for a few seconds while the machine it is installing reboots.
_MAX_POLL_FAILURES = 12


class GatewayAPIError(RuntimeError):
    """The gateway answered with an error, or something it should not have."""

    def __init__(self, message: str, *, status: int = 0, code: str = ""):
        super().__init__(message)
        self.status = status
        self.code = code


class GatewayTransientError(GatewayAPIError, TransientAPIError):
    """5xx or connection-level error worth retrying. See shared._retry."""


# ---------------------------------------------------------------------------
# REST client
# ---------------------------------------------------------------------------

class GatewayClient:
    """Minimal Vector Gateway client. Only the endpoints VME needs."""

    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float = 15.0,
        session: Any = None,
    ):
        if "://" not in base_url:
            base_url = f"http://{base_url}"
        self.base = base_url.rstrip("/")
        self._token = token
        self._timeout = timeout
        self._session = session or requests.Session()

    @transient_retry()
    def _request(self, method: str, path: str, *, auth: bool = True, **kwargs: Any) -> Any:
        headers = dict(kwargs.pop("headers", {}) or {})
        if auth:
            headers["Authorization"] = f"Bearer {self._token}"
        kwargs.setdefault("timeout", self._timeout)
        url = self.base + path
        try:
            resp = self._session.request(method, url, headers=headers, **kwargs)
        except requests.RequestException as exc:
            raise GatewayTransientError(f"{method} {path} network error: {exc}") from exc

        if 500 <= resp.status_code < 600:
            raise GatewayTransientError(
                f"{method} {path} -> HTTP {resp.status_code}: {resp.text.strip()[:200]}",
                status=resp.status_code,
            )
        try:
            body = resp.json() if resp.text else None
        except ValueError:
            body = None
        if resp.status_code >= 400:
            message = ""
            code = ""
            if isinstance(body, dict):
                message = str(body.get("error") or "")
                code = str(body.get("code") or "")
            raise GatewayAPIError(
                message or f"{method} {path} -> HTTP {resp.status_code}: {resp.text.strip()[:300]}",
                status=resp.status_code,
                code=code,
            )
        if body is None:
            raise GatewayAPIError(f"{method} {path} returned no JSON: {resp.text[:200]}")
        return body

    def nodes(self) -> list[dict[str, Any]]:
        body = self._request("GET", "/api/v1/nodes", auth=False)
        return body if isinstance(body, list) else []

    def claim(
        self,
        *,
        mac: str,
        target: str,
        mode: str = "",
        services: list[str] | None = None,
        ssh_keys: list[str] | None = None,
        claimed_by: str = "vme",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"mac": mac, "target": target, "claimed_by": claimed_by}
        if mode:
            payload["boot_mode"] = mode
        if services:
            payload["services"] = services
        if ssh_keys:
            payload["ssh_keys"] = ssh_keys
        return self._request("POST", "/api/v1/claim", json=payload)

    def reset(self) -> dict[str, Any]:
        return self._request("POST", "/api/v1/reset", json={"operator": "vme"})

    def result(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/result")


# ---------------------------------------------------------------------------
# Backend
# ---------------------------------------------------------------------------

class GatewayBackend(Backend):
    slug = "gateway"
    description = (
        "Install a machine from a Vector Gateway running on the site's router: "
        "discover, hold in quarantine, claim, network-boot, install. "
        "Needs VECTOR_GATEWAY_URL (or gateway.url) and an operator token."
    )

    def __init__(
        self,
        *,
        client: GatewayClient | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ):
        # Injectable so tests drive the poll loop without a real router or real waiting.
        self._client = client
        self._sleep = sleep
        self._monotonic = monotonic

    def deploy(self, cfg: dict[str, Any], *, verbose: bool = False) -> BackendResult:
        started_at = datetime.now(timezone.utc)

        client = self._client or self._build_client(cfg)

        target_cfg = cfg.get("target", {}) or {}
        os_slug = str(_cfg_get(cfg, "gateway.target") or target_cfg.get("os") or "")
        if not os_slug:
            return _failed(started_at, "no OS target: set target.os (for example ubuntu-server).")

        mode = str(_cfg_get(cfg, "gateway.mode") or "")
        services = [str(s) for s in (_cfg_get(cfg, "gateway.services") or [])]
        ssh_key = str(target_cfg.get("ssh_public_key") or "").strip()
        timeout_s = float(_cfg_get(cfg, "gateway.timeout_minutes") or _DEFAULT_TIMEOUT_MIN) * 60
        poll_s = float(_cfg_get(cfg, "gateway.poll_seconds") or _DEFAULT_POLL_SECONDS)

        try:
            mac = self._resolve_mac(client, target_cfg)
        except GatewayAPIError as exc:
            return _failed(started_at, f"could not reach the gateway at {client.base}: {exc}")
        if not mac:
            return _failed(
                started_at,
                "no target MAC: set target.mac, or give the gateway a target "
                "(VECTOR_TARGET_MAC on the router) so it can be read from /api/v1/nodes.",
            )

        try:
            if _cfg_get(cfg, "gateway.reset_first"):
                client.reset()
            claim = client.claim(
                mac=mac,
                target=os_slug,
                mode=mode,
                services=services,
                ssh_keys=[ssh_key] if ssh_key else [],
            )
        except GatewayAPIError as exc:
            hint = ""
            if exc.status == 409:
                hint = " Run `vector reset` on the router, or set gateway.reset_first: true."
            return _failed(started_at, f"claim rejected: {exc}.{hint}")

        eff_mode = str(claim.get("boot_mode") or mode or "default")
        print(
            f"  [gateway] claimed {mac} for {claim.get('target', os_slug)} [{eff_mode}]. "
            "Power on the machine and boot it from the network."
        )

        return self._wait_for_result(
            client, cfg, started_at, mac=mac, os_slug=os_slug,
            timeout_s=timeout_s, poll_s=poll_s, verbose=verbose,
        )

    # -------------------------------------------------------------------

    def _build_client(self, cfg: dict[str, Any]) -> GatewayClient:
        url = os.environ.get("VECTOR_GATEWAY_URL") or _cfg_get(cfg, "gateway.url")
        if not url:
            fatal(
                "gateway backend needs the gateway's address.",
                hint="set VECTOR_GATEWAY_URL or gateway.url, for example http://192.168.8.1:8088",
            )
        token = _load_token(cfg)
        if not token:
            fatal(
                "gateway backend needs the operator token.",
                hint="set VECTOR_OPERATOR_TOKEN, or gateway.token_file to a file holding it "
                     "(on the router: /etc/vector-gateway/operator.token).",
            )
        return GatewayClient(str(url), token)

    @staticmethod
    def _resolve_mac(client: GatewayClient, target_cfg: dict[str, Any]) -> str:
        configured = str(target_cfg.get("mac") or "").strip().lower()
        if configured:
            return configured
        for node in client.nodes():
            mac = str(node.get("mac") or "").lower()
            if mac and mac != _UNASSIGNED_MAC:
                return mac
        return ""

    def _wait_for_result(
        self,
        client: GatewayClient,
        cfg: dict[str, Any],
        started_at: datetime,
        *,
        mac: str,
        os_slug: str,
        timeout_s: float,
        poll_s: float,
        verbose: bool,
    ) -> BackendResult:
        deadline = self._monotonic() + timeout_s
        last_stage = ""
        failures = 0
        result: dict[str, Any] = {}

        while True:
            try:
                result = client.result()
                failures = 0
            except GatewayTransientError as exc:
                failures += 1
                if failures >= _MAX_POLL_FAILURES:
                    return _failed(started_at, f"lost contact with the gateway: {exc}")
                self._sleep(poll_s)
                continue
            except GatewayAPIError as exc:
                # A 4xx will not fix itself (bad token, wrong URL), so do not keep polling.
                return _failed(started_at, f"gateway refused the status request: {exc}")

            stage = str(result.get("stage") or "")
            if stage != last_stage:
                last_stage = stage
                if verbose:
                    step = (result.get("extra") or {}).get("install_step") or ""
                    print(f"  [gateway] {stage}" + (f" - {step}" if step else ""))

            if result.get("done"):
                break
            if self._monotonic() >= deadline:
                return _failed(
                    started_at,
                    f"timed out after {timeout_s / 60:.0f} minutes at stage '{stage}'. "
                    "The gateway keeps the claim; run `vector reset` on the router to start over.",
                )
            self._sleep(poll_s)

        if not result.get("success"):
            return _failed(
                started_at,
                str(result.get("error") or f"gateway ended in state '{result.get('state')}' at stage '{stage}'"),
            )

        tgt = result.get("target") or {}
        extra = result.get("extra") or {}
        target_cfg = cfg.get("target", {}) or {}
        completed_at = _parse_time(result.get("completed_at")) or datetime.now(timezone.utc)
        return BackendResult(
            success=True,
            backend="gateway",
            started_at=started_at,
            completed_at=completed_at,
            target_ip=str(tgt.get("ip") or ""),
            target_hostname=str(target_cfg.get("hostname") or ""),
            target_mac=str(tgt.get("mac") or mac),
            # Keep VME's own OS slug: the manifest's target.os uses slugs, the gateway
            # reports a display name.
            target_os=os_slug,
            iso_name=f"gateway:{tgt.get('id') or os_slug}:{tgt.get('boot_mode') or 'default'}",
            extra={
                "gateway_url": client.base,
                "gateway_target": tgt.get("id", ""),
                "gateway_os_reported": tgt.get("os", ""),
                "gateway_boot_mode": tgt.get("boot_mode", ""),
                "gateway_generation": extra.get("generation"),
                "gateway_elapsed_seconds": extra.get("elapsed_seconds"),
                "services": extra.get("services") or [],
                "attestation": extra.get("attestation"),
            },
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _load_token(cfg: dict[str, Any]) -> str:
    env = os.environ.get("VECTOR_OPERATOR_TOKEN", "").strip()
    if env:
        return env
    path = _cfg_get(cfg, "gateway.token_file")
    if path:
        try:
            return Path(str(path)).expanduser().read_text(encoding="utf-8").strip()
        except OSError as exc:
            fatal(f"cannot read gateway.token_file '{path}': {exc}")
    return ""


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _cfg_get(cfg: dict[str, Any], path: str, default: Any = None) -> Any:
    """Read 'a.b.c' out of a nested config dict. Missing -> default."""
    cur: Any = cfg
    for part in path.split("."):
        if not isinstance(cur, dict):
            return default
        cur = cur.get(part)
        if cur is None:
            return default
    return cur


def _failed(started_at: datetime, msg: str) -> BackendResult:
    return BackendResult(
        success=False,
        backend="gateway",
        started_at=started_at,
        completed_at=datetime.now(timezone.utc),
        error=msg,
    )
