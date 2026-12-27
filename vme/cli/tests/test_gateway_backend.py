"""Tests for the VME `gateway` backend.

No router is involved. A fake session stands in for HTTP, and a fake client
stands in for the gateway when the poll loop is under test, with an injected
clock so nothing waits. The Rust side of the contract (the `/api/v1/result`
shape) is covered by the gateway repo's own tests; the sample result here
mirrors what those tests assert.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import pytest
import requests
import typer

from vme import backends as vme_backends
from vme.backends.gateway import (
    GatewayAPIError,
    GatewayBackend,
    GatewayClient,
    GatewayTransientError,
)

MAC = "3c:2c:30:98:b0:91"


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class _Resp:
    def __init__(self, status: int, body: Any = None, text: str | None = None):
        self.status_code = status
        self._body = body
        self.text = text if text is not None else (json.dumps(body) if body is not None else "")

    def json(self) -> Any:
        if self._body is None:
            raise ValueError("no json")
        return self._body


class _Session:
    """Records requests and replays canned responses keyed by (method, path)."""

    def __init__(self, routes: dict[tuple[str, str], _Resp | Exception]):
        self.routes = routes
        self.calls: list[dict[str, Any]] = []

    def request(self, method: str, url: str, **kwargs: Any) -> _Resp:
        path = "/" + url.split("/", 3)[3]
        self.calls.append({"method": method, "path": path, **kwargs})
        out = self.routes[(method, path)]
        if isinstance(out, Exception):
            raise out
        return out


def _result(state: str = "in_progress", stage: str = "installing_os", **over: Any) -> dict[str, Any]:
    base = {
        "backend": "gateway",
        "state": state,
        "stage": stage,
        "success": state == "active",
        "done": state in ("active", "failed"),
        "generated_at": "2026-10-27T10:00:00Z",
        "started_at": "2026-10-27T09:50:00Z",
        "target": {"id": "ubuntu", "os": "Ubuntu 24.04 LTS", "mac": MAC, "ip": "192.168.8.210",
                   "boot_mode": "disk-install"},
        "extra": {"generation": 3, "elapsed_seconds": 612.0, "services": ["prism"],
                  "attestation": {"os_name": "Ubuntu 24.04.3 LTS"}},
    }
    if state == "active":
        base["completed_at"] = "2026-10-27T10:00:00Z"
    base.update(over)
    return base


class _FakeClient:
    """Stands in for GatewayClient when only the backend's own logic is tested."""

    base = "http://gw.test:8088"

    def __init__(self, results: list[Any], *, claim: Any = None, nodes: list[dict] | None = None):
        self._results = list(results)
        self._claim = claim if claim is not None else {"target": "ubuntu", "boot_mode": "disk-install"}
        self._nodes = nodes or []
        self.claims: list[dict[str, Any]] = []
        self.resets = 0

    def nodes(self) -> list[dict]:
        return self._nodes

    def claim(self, **kwargs: Any) -> dict[str, Any]:
        self.claims.append(kwargs)
        if isinstance(self._claim, Exception):
            raise self._claim
        return self._claim

    def reset(self) -> dict[str, Any]:
        self.resets += 1
        return {"status": "reset"}

    def result(self) -> dict[str, Any]:
        item = self._results.pop(0) if len(self._results) > 1 else self._results[0]
        if isinstance(item, Exception):
            raise item
        return item


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def _backend(client: _FakeClient, clock: _Clock | None = None) -> GatewayBackend:
    clock = clock or _Clock()
    return GatewayBackend(client=client, sleep=clock.sleep, monotonic=clock.monotonic)  # type: ignore[arg-type]


def _cfg(**over: Any) -> dict[str, Any]:
    cfg: dict[str, Any] = {
        "backend": "gateway",
        "target": {"os": "ubuntu-server", "mac": MAC, "hostname": "node-01",
                   "ssh_public_key": "ssh-ed25519 AAAA test"},
        "gateway": {"url": "http://gw.test:8088", "poll_seconds": 1, "timeout_minutes": 5},
    }
    cfg.update(over)
    return cfg


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

def test_gateway_backend_is_registered() -> None:
    assert "gateway" in vme_backends.available()
    assert vme_backends.lookup("gateway") is GatewayBackend
    assert GatewayBackend.slug == "gateway"


# ---------------------------------------------------------------------------
# HTTP client
# ---------------------------------------------------------------------------

def test_client_sends_the_bearer_token_except_on_the_public_nodes_call() -> None:
    session = _Session({
        ("GET", "/api/v1/nodes"): _Resp(200, [{"mac": MAC}]),
        ("GET", "/api/v1/result"): _Resp(200, _result()),
    })
    client = GatewayClient("gw.test:8088", "s3cret", session=session)
    assert client.base == "http://gw.test:8088"

    client.nodes()
    client.result()
    assert "Authorization" not in session.calls[0]["headers"]
    assert session.calls[1]["headers"]["Authorization"] == "Bearer s3cret"


def test_client_claim_posts_the_fields_the_gateway_expects() -> None:
    session = _Session({("POST", "/api/v1/claim"): _Resp(200, {"status": "claimed"})})
    GatewayClient("http://gw.test", "t", session=session).claim(
        mac=MAC, target="ubuntu-server", mode="disk-install",
        services=["prism"], ssh_keys=["ssh-ed25519 AAAA"],
    )
    body = session.calls[0]["json"]
    assert body == {"mac": MAC, "target": "ubuntu-server", "claimed_by": "vme",
                    "boot_mode": "disk-install", "services": ["prism"],
                    "ssh_keys": ["ssh-ed25519 AAAA"]}


def test_client_surfaces_the_gateways_own_error_message_and_code() -> None:
    session = _Session({("POST", "/api/v1/claim"): _Resp(
        400, {"error": "No boot image is configured for 'proxmox' yet.", "code": "NO_BOOT_IMAGE"})})
    with pytest.raises(GatewayAPIError) as exc:
        GatewayClient("http://gw.test", "t", session=session).claim(mac=MAC, target="proxmox")
    assert exc.value.status == 400
    assert exc.value.code == "NO_BOOT_IMAGE"
    assert "No boot image" in str(exc.value)
    assert not isinstance(exc.value, GatewayTransientError)
    assert len(session.calls) == 1, "a 4xx must not be retried"


def test_client_marks_5xx_and_network_errors_transient(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tenacity.nap.time.sleep", lambda _s: None)
    for out in (_Resp(503, text="busy"), requests.ConnectionError("down")):
        session = _Session({("GET", "/api/v1/result"): out})
        with pytest.raises(GatewayTransientError):
            GatewayClient("http://gw.test", "t", session=session).result()
        assert len(session.calls) == 3, "retried up to the shared policy limit"


# ---------------------------------------------------------------------------
# deploy(): success path
# ---------------------------------------------------------------------------

def test_deploy_returns_a_backend_result_the_cli_can_build_a_manifest_from() -> None:
    client = _FakeClient([_result(), _result("active", "complete")])
    res = _backend(client).deploy(_cfg())

    assert res.success and res.backend == "gateway"
    assert res.target_mac == MAC
    assert res.target_ip == "192.168.8.210"
    assert res.target_hostname == "node-01"
    assert res.target_os == "ubuntu-server", "VME slug is kept, not the display name"
    assert res.iso_name == "gateway:ubuntu:disk-install"
    assert res.completed_at == datetime(2026, 10, 27, 10, 0, tzinfo=timezone.utc)
    assert res.extra["services"] == ["prism"]
    assert res.extra["attestation"] == {"os_name": "Ubuntu 24.04.3 LTS"}
    assert res.extra["gateway_generation"] == 3
    assert "token" not in json.dumps(res.extra).lower()

    claim = client.claims[0]
    assert claim["mac"] == MAC and claim["target"] == "ubuntu-server"
    assert claim["ssh_keys"] == ["ssh-ed25519 AAAA test"]


def test_deploy_passes_mode_services_and_gateway_target_override() -> None:
    client = _FakeClient([_result("active", "complete")])
    _backend(client).deploy(_cfg(gateway={
        "url": "http://gw.test:8088", "mode": "liveboot", "services": ["a", "b"], "target": "coreos"}))
    claim = client.claims[0]
    assert (claim["mode"], claim["services"], claim["target"]) == ("liveboot", ["a", "b"], "coreos")


def test_deploy_reads_the_mac_from_the_gateway_when_the_config_has_none() -> None:
    cfg = _cfg()
    del cfg["target"]["mac"]
    client = _FakeClient([_result("active", "complete")],
                         nodes=[{"mac": "00:00:00:00:00:00"}, {"mac": MAC.upper()}])
    res = _backend(client).deploy(cfg)
    assert res.success and client.claims[0]["mac"] == MAC


def test_deploy_resets_first_only_when_asked() -> None:
    client = _FakeClient([_result("active", "complete")])
    _backend(client).deploy(_cfg())
    assert client.resets == 0

    client = _FakeClient([_result("active", "complete")])
    _backend(client).deploy(_cfg(gateway={"url": "http://gw.test", "reset_first": True}))
    assert client.resets == 1


# ---------------------------------------------------------------------------
# deploy(): failure paths
# ---------------------------------------------------------------------------

def test_deploy_without_a_target_mac_or_gateway_target_fails_clearly() -> None:
    cfg = _cfg()
    del cfg["target"]["mac"]
    res = _backend(_FakeClient([_result()], nodes=[{"mac": "00:00:00:00:00:00"}])).deploy(cfg)
    assert not res.success and "no target MAC" in res.error


def test_deploy_without_an_os_target_fails_clearly() -> None:
    cfg = _cfg()
    del cfg["target"]["os"]
    res = _backend(_FakeClient([_result()])).deploy(cfg)
    assert not res.success and "target.os" in res.error


def test_claim_conflict_explains_how_to_recover() -> None:
    err = GatewayAPIError("Node is currently 'active' and cannot be claimed without reset",
                          status=409, code="NODE_NOT_QUARANTINED")
    res = _backend(_FakeClient([_result()], claim=err)).deploy(_cfg())
    assert not res.success
    assert "vector reset" in res.error and "reset_first" in res.error


def test_claim_rejection_for_an_unbootable_target_is_reported_verbatim() -> None:
    err = GatewayAPIError("No boot image is configured for 'proxmox' yet.", status=400,
                          code="NO_BOOT_IMAGE")
    res = _backend(_FakeClient([_result()], claim=err)).deploy(_cfg())
    assert not res.success and "No boot image is configured for 'proxmox'" in res.error


def test_a_failed_gateway_run_returns_the_gateways_reason() -> None:
    failed = _result("failed", "failed", error="Stage 'installing_os' timed out after 1200s")
    res = _backend(_FakeClient([failed])).deploy(_cfg())
    assert not res.success and "timed out after 1200s" in res.error


def test_polling_gives_up_at_the_deadline_and_says_where_it_stopped() -> None:
    clock = _Clock()
    res = _backend(_FakeClient([_result()]), clock).deploy(
        _cfg(gateway={"url": "http://gw.test", "poll_seconds": 30, "timeout_minutes": 1}))
    assert not res.success
    assert "timed out after 1 minutes at stage 'installing_os'" in res.error
    assert clock.now >= 60


def test_polling_tolerates_a_brief_outage_but_not_a_long_one() -> None:
    blip = GatewayTransientError("network error")
    ok = _backend(_FakeClient([blip, blip, _result("active", "complete")])).deploy(_cfg())
    assert ok.success

    clock = _Clock()
    lost = _backend(_FakeClient([blip]), clock).deploy(_cfg())
    assert not lost.success and "lost contact with the gateway" in lost.error
    assert len(clock.slept) >= 11, "waited between attempts, not a tight loop"


def test_a_rejected_status_request_fails_immediately() -> None:
    clock = _Clock()
    res = _backend(_FakeClient([GatewayAPIError("Unauthorized", status=401)]), clock).deploy(_cfg())
    assert not res.success and "refused the status request" in res.error
    assert clock.slept == []


# ---------------------------------------------------------------------------
# Configuration: address and token
# ---------------------------------------------------------------------------

def test_missing_gateway_address_or_token_exits_with_a_hint(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VECTOR_GATEWAY_URL", raising=False)
    monkeypatch.delenv("VECTOR_OPERATOR_TOKEN", raising=False)
    with pytest.raises(typer.Exit):
        GatewayBackend().deploy({"target": {"os": "ubuntu-server"}})
    with pytest.raises(typer.Exit):
        GatewayBackend().deploy({"target": {"os": "ubuntu-server"}, "gateway": {"url": "http://gw.test"}})


def test_token_comes_from_the_environment_or_a_file_never_from_the_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from vme.backends.gateway import _load_token

    monkeypatch.delenv("VECTOR_OPERATOR_TOKEN", raising=False)
    assert _load_token({"gateway": {"token": "inline-secret"}}) == ""

    token_file = tmp_path / "operator.token"
    token_file.write_text("from-file\n")
    assert _load_token({"gateway": {"token_file": str(token_file)}}) == "from-file"

    monkeypatch.setenv("VECTOR_OPERATOR_TOKEN", "from-env")
    assert _load_token({"gateway": {"token_file": str(token_file)}}) == "from-env"
