"""Local TLS integration for the RK OTA Guard. All test keys are ephemeral."""

import http.client
import json
import socket
import ssl
import threading
from unittest.mock import patch

import pytest

from gateway.crypto.pki import create_ca, issue, subject_dns
from gateway.ota_guard import FIXED, Guard, Server, valid_policy


POLICY = dict(FIXED, policy_id="ota-v1", policy_version=1, enabled=True, name="升级预检")
CHECK = dict(request_id="request-001", demo_run_id="demo-001")


@pytest.fixture
def guard(tmp_path):
    ca = tmp_path / "ca"
    create_ca(ca)
    issue(ca, tmp_path / "guard", "gateway", "ota-guard")
    for client in ("ota-admin", "ota-test", "other"):
        issue(ca, tmp_path / client, "robot", client)
    foreign = tmp_path / "foreign"
    create_ca(foreign)
    issue(foreign, tmp_path / "stranger", "robot", "ota-admin")
    records = []
    policy = Guard(report=records.append)
    with Server(("127.0.0.1", 0), tmp_path / "guard", policy, timeout_seconds=.45) as server:
        worker = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        worker.start()

        def connect(role="ota-admin", old_tls=False):
            ctx = ssl.create_default_context(cafile=str(ca / "ca.pem"))
            if role:
                ctx.load_cert_chain(tmp_path / role / "cert.pem", tmp_path / role / "key.pem")
            if old_tls:
                ctx.maximum_version = ssl.TLSVersion.TLSv1_2
            sock = socket.create_connection(server.server_address, timeout=2)
            return ctx.wrap_socket(sock, server_hostname=subject_dns("gateway", "ota-guard"))

        def call(path, body=None, role="ota-admin"):
            with connect(role) as sock:
                assert sock.version() == "TLSv1.3"
                message = json.dumps(body).encode() if body is not None else b""
                method = "POST" if message else "GET"
                sock.sendall((f"{method} {path} HTTP/1.1\r\nHost: guard\r\n"
                              f"Content-Type: application/json\r\nContent-Length: {len(message)}\r\n\r\n"
                              ).encode() + message)
                with http.client.HTTPResponse(sock) as response:
                    response.begin()
                    return response.status, json.loads(response.read())

        try:
            yield call, connect, records, policy
        finally:
            server.shutdown()
            worker.join()


def test_policy_receipt_precheck_and_default_deny(guard):
    call, _, records, _ = guard
    assert call("/health")[1]["policy"] is None
    assert call("/precheck", CHECK)[1]["reason"] == "no_policy"
    assert call("/policy", POLICY, "ota-test")[0] == 403
    assert call("/policy", POLICY)[1]["status"] == "active"
    assert [e["result"] for e in records[-2:]] == ["received", "active"]
    assert records[-1]["request_id"] != records[-2]["request_id"]
    assert call("/health")[1]["policy"] == POLICY
    assert call("/policy", POLICY)[0] == 200
    assert call("/policy", dict(POLICY, name="conflict"))[0] == 409
    assert call("/policy", dict(POLICY, policy_version=2, target_port=81))[0] == 400
    assert call("/health")[1]["policy"] == POLICY
    for role, expected in ((None, 401), ("other", 403), ("ota-test", 403), ("ota-admin", 200)):
        code, event = call("/precheck", CHECK, role)
        assert code == expected
        assert event == records[-1]
        assert event["forwarded"] is False and event["latency_ms"] >= 0
        assert event["result"] == ("allowed" if code == 200 else "denied")
        assert event["request_id"] == CHECK["request_id"]
    assert call("/probe", CHECK)[1]["reason"] == "backend_not_configured"
    assert call("/policy", dict(POLICY, policy_version=2, enabled=False))[0] == 200
    assert call("/precheck", CHECK)[1]["reason"] == "policy_disabled"
    assert call("/policy", POLICY)[0] == 409
    status = call("/health")[1]
    assert status["policy"]["policy_version"] == 2
    assert status["denied_forwarded"] == status["forwarded_total"] == 0


@pytest.mark.parametrize("invalid", [
    {"auth": "none"}, {"audit": False}, {"audit": 1}, {"default_action": "allow"},
    {"policy_version": True}, {"policy_version": -1}, {"enabled": 1}, {"target_port": 80.0},
    {"target_url": "https://invalid.test"}, {"device_id": "other"}, {"permission": "install"},
    {"name": "bad\nname"}, {"policy_id": "x" * 97},
])
def test_policy_schema(invalid):
    assert not valid_policy(dict(POLICY, **invalid))


def test_tls_identity_limits_and_timeout(guard):
    call, connect, records, _ = guard
    with pytest.raises(ssl.SSLError):
        connect(old_tls=True)
    with pytest.raises((OSError, http.client.HTTPException)):
        call("/precheck", CHECK, role="stranger")
    assert call("/health", role=None)[0] == 401
    for tail in (b"Content-Length: 4097\r\n\r\n", b"Transfer-Encoding: chunked\r\n\r\n",
                 b"Content-Length: 0\r\nContent-Length: 4\r\n\r\n",
                 b'Content-Length: 13\r\n\r\n{"a":1,"a":2}', b""):
        with connect() as sock:
            sock.sendall(b"POST /precheck HTTP/1.1\r\nHost: guard\r\nContent-Type: application/json\r\n" + tail)
            response = http.client.HTTPResponse(sock)
            response.begin()
            assert response.status == 400
            assert json.loads(response.read())["result"] == "denied"
    assert records[-1]["reason"] == "request_timeout"
    assert any(event["reason"] == "tls_rejected" for event in records)


def test_only_authorized_fixed_head_can_reach_backend(guard):
    call, _, _, policy = guard
    policy.upstream = ("192.0.2.7", "/status")
    with patch("gateway.ota_guard.http.client.HTTPConnection") as backend:
        assert call("/policy", POLICY)[0] == 200
        assert call("/probe", CHECK, None)[0] == 401
        assert call("/probe", CHECK, "ota-test")[0] == 403
        assert call("/probe", dict(CHECK, url="/other"))[0] == 400
        assert call("/probe?x", CHECK)[0] == 400
        assert call("/precheck", CHECK)[0] == 200
        backend.assert_not_called()
        backend.return_value.getresponse.return_value.status = 200
        assert call("/probe", CHECK)[1]["forwarded"] is True
        backend.assert_called_once_with("192.0.2.7", 80, timeout=2)
        backend.return_value.request.assert_called_once_with("HEAD", "/status", headers={"Connection": "close"})
        backend.return_value.getresponse.return_value.status = 302
        assert call("/probe", CHECK)[0] == 502
        backend.return_value.connect.side_effect = TimeoutError
        assert call("/probe", CHECK)[0] == 502
        status = call("/health")[1]
        assert status["forwarded_total"] == 2 and status["denied_forwarded"] == 0


def test_reserved_package_hook_is_fail_closed():
    from unittest.mock import Mock
    args = (None, b"{}", b"", b"", 0)
    assert not Guard().verify_package(*args)
    assert not Guard(package_verifier=Mock(side_effect=ValueError)).verify_package(*args)
    assert not Guard(package_verifier=Mock(return_value="digest_mismatch")).verify_package(*args)
    assert Guard(package_verifier=Mock(return_value="verified")).verify_package(*args)
