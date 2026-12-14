"""No device access. Exercise the external observer contract on loopback."""
import asyncio
import http.client
import json
import socket
import ssl
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from cloud.backend.demo_hub import Hub, MAX_BODY
from cloud.backend.demo_reports import listen, receiver, reporter_token
from gateway.crypto.pki import create_ca, issue, subject_dns

PATH = "/api/demo/report"
TOKEN = b"local-fixture-only-" * 2


@pytest.fixture
def hub():
    instance = Hub(":memory:")
    yield instance
    instance.close()


def observation(**overrides):
    return dict(dict(demo_run_id="round", request_id="one", timestamp=datetime.now(timezone.utc).isoformat(),
                     access_path="direct", result="unreachable"), **overrides)


def test_demo_observation_scope(hub, monkeypatch):
    client = TestClient(receiver(hub, lambda: "round", TOKEN, "cpe-agent"))
    assert client.get(PATH + "/session").status_code == 403
    assert client.post(PATH, json=observation()).status_code == 403
    client.headers["Authorization"] = "Bearer " + TOKEN.decode()
    for path in ("state", "events", "policy", "check", "stream"):
        assert client.get("/api/demo/" + path).status_code == 404
        assert client.post("/api/demo/" + path, json={}).status_code == 404
    assert client.get("/api/dashboard").status_code == 404
    assert client.get(PATH + "/session").json()["demo_run_id"] == "round"
    assert client.post(PATH, json=observation(demo_run_id="other")).status_code == 409
    assert client.post(PATH, content="{}").status_code == 415
    client.headers["Content-Type"] = "application/json"
    assert client.post(PATH, content=b" " * (MAX_BODY + 1)).status_code == 413
    assert client.post(PATH, content=b'{"a":0,"a":1}').status_code == 422
    for invalid in [dict(access_path="unknown"), dict(data_mode="history"), dict(source="guard"),
                    dict(forwarded=False), dict(count=2), dict(count=True), dict(evidence_source="spoof"),
                    dict(duration_ms=True), dict(duration_ms=-1), dict(duration_ms=3600001),
                    dict(device_id="other"), dict(result="root_confirmed"), dict(result="blocked"),
                    dict(timestamp="2025-01-01"), dict(behavior_impact="raw"), dict(evidence_ref="a/b"),
                    *[dict(timestamp=(datetime.now(timezone.utc)+timedelta(seconds=s)).isoformat())
                      for s in (-125, 125)]]:
        assert client.post(PATH, json=observation(**invalid)).status_code == 422

    async def slow(request):
        raise asyncio.TimeoutError

    monkeypatch.setattr("cloud.backend.demo_reports.read_report", slow)
    assert client.post(PATH, json=observation()).status_code == 408
    assert not hub.revision()


def test_demo_correlate_and_retain_observations(hub):
    round_id = "round"
    client = TestClient(receiver(hub, lambda: round_id, TOKEN, "cpe-agent"),
                        headers={"Authorization": "Bearer " + TOKEN.decode()})
    direct = observation()
    guard = observation(access_path="guard", result="denied")
    saved = client.post(PATH, json=direct).json()
    assert saved["request_id"] == "one"
    assert client.post(PATH, json=direct).json() == saved
    assert client.post(PATH, json=dict(direct, result="reachable")).status_code == 422
    assert client.post(PATH, json=guard).status_code == 200
    assert hub.revision() == 2
    data = hub.snapshot("round")
    assert data["metrics"]["blocked"] == 0 and data["metrics"]["block_rate"] is None
    assert data["metrics"]["guard_tests"] == data["metrics"]["direct_tests"] == 1
    decision = dict(demo_run_id="round", event_type="decision", request_id="one", action="precheck",
                    policy_id="test", policy_version=1, result="denied", forwarded=False,
                    reason="authentication_required")
    hub.ingest("guard", dict(decision, request_id="unrelated"))
    hub.ingest("guard", dict(decision, data_mode="replay"))
    assert hub.snapshot("round")["report_decision"] is None
    hub.ingest("guard", decision)
    hub.ingest("reporter", dict(direct, data_mode="history", count=50, evidence_ref="archive"))
    for _ in range(105):
        hub.ingest("jetson", dict(demo_run_id="round", details={}))
    data = hub.snapshot("round")
    assert data["report_decision"]["request_id"] == "one"
    assert data["metrics"]["guard_tests"] == data["metrics"]["blocked"] == 2
    assert data["live_reports"]["direct"]["result"] == "unreachable"
    assert data["live_reports"]["guard"]["evidence_source"] == "cpe-agent"
    round_id = "next"
    assert client.get(PATH + "/session").json()["demo_run_id"] == "next"
    assert client.post(PATH, json=direct).status_code == 409
    assert hub.snapshot("next")["live_reports"] == {"direct": None, "guard": None}


def test_demo_report_credentials(tmp_path, monkeypatch):
    path = tmp_path / "token"
    path.write_bytes(TOKEN)
    monkeypatch.setenv("EFW_REPORTER_FILE", str(path))
    path.chmod(0o644)
    with pytest.raises(ValueError):
        reporter_token()
    path.chmod(0o600)
    with pytest.raises(ValueError):
        reporter_token(TOKEN)
    assert reporter_token() == TOKEN


def test_demo_observer_mtls(tmp_path, hub):
    ca = tmp_path / "ca"
    create_ca(ca)
    issue(ca, tmp_path / "server", "cloud", "reports")
    issue(ca, tmp_path / "client", "robot", "observer")
    api = receiver(hub, lambda: "round", TOKEN, "agent")
    certs = (tmp_path / "server/cert.pem", tmp_path / "server/key.pem", ca / "ca.pem")
    with pytest.raises(ValueError), listen(api, "0.0.0.0", 0, *certs):
        pass

    def call(identity=True, old_tls=False):
        ctx = ssl.create_default_context(cafile=str(ca / "ca.pem"))
        if identity:
            ctx.load_cert_chain(tmp_path / "client/cert.pem", tmp_path / "client/key.pem")
        if old_tls:
            ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        with socket.create_connection(("127.0.0.1", port), 3) as raw:
            with ctx.wrap_socket(raw, server_hostname=subject_dns("cloud", "reports")) as sock:
                assert sock.version() == "TLSv1.3"
                sock.sendall(b"GET /api/demo/report/session HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer "
                             + TOKEN + b"\r\nConnection: close\r\n\r\n")
                with http.client.HTTPResponse(sock) as response:
                    response.begin()
                    assert response.status == 200
                    return json.loads(response.read())

    with listen(api, "127.0.0.1", 0, *certs) as port:
        with pytest.raises((OSError, http.client.RemoteDisconnected)):
            call(identity=False)
        with pytest.raises(OSError):
            call(old_tls=True)
        assert call()["agent_id"] == "agent"
