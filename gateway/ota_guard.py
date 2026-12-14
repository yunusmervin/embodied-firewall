"""Standalone ota-guardd for DEMO_PROXY. Python 3.10+, no package installation.

One bounded HTTP/1.x request per TLS connection. No package upload or flashing.
Only an operator-pinned, read-only HEAD probe can reach the upstream. A fresh
process always denies until the controller delivers a policy.
"""

import argparse
import hashlib
import http.client
import ipaddress
import json
import re
import socket
import socketserver
import ssl
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}")
FIXED = dict(device_id="go2-real", service="OTA", target_port=80, auth="mtls",
             permission="precheck", default_action="deny", audit=True)
ADMIN = "ota-admin"
MAX_BODY = 4096


def valid_id(value):
    return isinstance(value, str) and ID.fullmatch(value) is not None


def valid_policy(doc):
    return (doc.keys() == FIXED.keys() | {"name", "policy_id", "policy_version", "enabled"}
            and all(type(doc[k]) is type(v) and doc[k] == v for k, v in FIXED.items())
            and valid_id(doc["policy_id"])
            and isinstance(doc["name"], str) and 1 <= len(doc["name"].strip()) <= len(doc["name"]) <= 80
            and doc["name"].isprintable()
            and type(doc["policy_version"]) is int and 0 < doc["policy_version"] < 2**53
            and type(doc["enabled"]) is bool)


def identity(cert):
    if not cert:
        return "anonymous"
    names = [v for attrs in cert["subject"] for k, v in attrs if k == "commonName"]
    for role in (ADMIN, "ota-test"):
        # Dedicated OTA CA, or gateway.crypto.pki.issue role-bound client.
        if names == [role]:
            return role
        digest = hashlib.sha256(role.encode("ascii")).hexdigest()[:48]
        if names == ["EFW robot " + role] and ("DNS", digest + ".robot.efw.invalid") in cert.get("subjectAltName", ()):
            return role
    return "unknown"


def unique_fields(items):
    if len(dict(items)) != len(items):
        raise ValueError("duplicate key")
    return dict(items)


def read_request(stream):
    # Restrict framing to the exact API. No keepalive, transfer coding or URL parsing.
    line = stream.readline(128)
    match = re.fullmatch(rb"(GET|POST) /(policy|health|precheck|probe) HTTP/1\.[01]\r\n", line)
    if not match:
        raise ValueError("bad request line")
    method, action = (v.decode("ascii") for v in match.groups())
    headers = {}
    remaining = 8192
    while remaining > 0:
        line = stream.readline(remaining)
        remaining -= len(line)
        if line == b"\r\n":
            break
        pair = re.fullmatch(rb"([A-Za-z0-9-]+):[ \t]*([ -~]*)\r\n", line)
        if not pair or pair[1].lower() in headers:
            raise ValueError("bad HTTP header")
        headers[pair[1].lower()] = pair[2].strip().lower()
    else:
        raise ValueError("headers too long")
    if b"transfer-encoding" in headers or b"expect" in headers or not headers.get(b"host"):
        raise ValueError("unsupported framing")
    size = headers.get(b"content-length", b"0")
    if not re.fullmatch(rb"[0-9]{1,4}", size) or int(size) > MAX_BODY:
        raise ValueError("payload too large")
    if action == "health" and method == "GET" and int(size) == 0:
        return action, {}
    if method != "POST" or action == "health" or headers.get(b"content-type", b"").split(b";")[0] != b"application/json":
        raise ValueError("bad method or media type")
    body = stream.read(int(size))
    if len(body) != int(size):
        raise ValueError("incomplete body")
    doc = json.loads(body.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(doc, dict):
        raise ValueError("object required")
    return action, doc


def emit(record):
    print(json.dumps(record, ensure_ascii=True, allow_nan=False), flush=True)


class Guard:
    def __init__(self, upstream=None, report=emit, package_verifier=None):
        self.package_verifier = package_verifier
        self.policy = None
        self.upstream = upstream
        self.report = report
        self.lock = threading.Lock()
        self.counts = dict(allowed=0, denied=0, failed=0, forwarded_total=0, denied_forwarded=0)

    def verify_package(self, trusted_key, manifest, signature, payload, current_version):
        """Reserved local hook compatible with ota_demo.verify_update. No HTTP upload."""
        if self.package_verifier is None:
            return False
        try:
            verdict = self.package_verifier(trusted_key, manifest, signature, payload, current_version)
            return verdict == "verified"
        except Exception:
            return False

    def decide(self, peer, action, body, started, error=None):
        # Serialize each policy transition and the corresponding data-plane decision.
        with self.lock:
            config = self.policy or {}
            event = dict(event_id=uuid.uuid4().hex, timestamp=datetime.now(timezone.utc).isoformat(),
                         event_type="policy" if action == "policy" else "decision",
                         device_id="go2-real", policy_id=config.get("policy_id", ""),
                         policy_version=config.get("policy_version", 0),
                         demo_run_id="", request_id=uuid.uuid4().hex, action=action,
                         forwarded=False, identity=peer)
            if action in ("precheck", "probe"):
                if body.keys() == {"request_id", "demo_run_id"} and all(valid_id(v) for v in body.values()):
                    event.update(body)
                else:
                    error = "invalid_request"

            def finish(code, result, reason):
                event.update(result=result, reason=reason,
                             latency_ms=round((time.monotonic() - started) * 1000, 3))
                if event["event_type"] == "decision":
                    self.counts[result] += 1
                    self.counts["denied_forwarded"] += int(result == "denied" and event["forwarded"])
                self.report(event.copy())
                if event["event_type"] == "policy":
                    return code, dict(status=result, reason=reason, policy=self.policy)
                return code, event

            if error or peer != ADMIN:
                reason = error or ("authentication_required" if peer == "anonymous" else "identity_not_authorized")
                code = 400 if error else 401 if peer == "anonymous" else 403
                if action == "policy":
                    event["event_type"] = "decision"
                return finish(code, "denied", reason)
            if action == "policy":
                if not valid_policy(body):
                    return finish(400, "failed", "invalid_policy")
                event.update(policy_id=body["policy_id"], policy_version=body["policy_version"])
                # Hub deduplicates by event type and request ID as well as event ID.
                self.report(dict(event, event_id=uuid.uuid4().hex, request_id=event["request_id"] + ".received",
                                 result="received", reason="validated"))
                if body["policy_version"] <= config.get("policy_version", 0) and body != config:
                    return finish(409, "failed", "stale_or_conflicting_version")
                self.policy = body.copy()
                return finish(200, "active", "applied")
            if action == "health":
                return 200, dict(status="active" if config else "inactive", policy=self.policy,
                                 probe_enabled=bool(self.upstream), package_verification=self.package_verifier is not None, **self.counts)
            if not config.get("enabled"):
                return finish(403, "denied", "policy_disabled" if config else "no_policy")
            if action == "precheck":
                return finish(200, "allowed", "authorized_precheck_only")
            if action != "probe" or not self.upstream:
                return finish(403, "denied", "backend_not_configured")
            host, path = self.upstream
            conn = http.client.HTTPConnection(host, 80, timeout=2)
            try:
                conn.connect()
                # Count the outbound attempt even if the backend never replies.
                self.counts["forwarded_total"] += 1
                event["forwarded"] = True
                conn.request("HEAD", path, headers={"Connection": "close"})
                status = conn.getresponse().status
            except (OSError, http.client.HTTPException):
                return finish(502, "failed", "backend_unavailable")
            finally:
                conn.close()
            event["upstream_status"] = status
            if not 200 <= status < 300:
                return finish(502, "failed", "backend_rejected")
            return finish(200, "allowed", "backend_head")


def expire_connection(conn):
    # Per-read socket timeouts alone would allow an indefinitely slow sender.
    try:
        conn.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        started = time.monotonic()
        guard = self.server.guard
        peer = None
        try:
            conn = self.server.context.wrap_socket(self.request, server_side=True, do_handshake_on_connect=False)
            with conn:
                conn.settimeout(self.server.timeout_seconds)
                conn.do_handshake()
                peer = identity(conn.getpeercert())
                started = time.monotonic()
                deadline = threading.Timer(self.server.timeout_seconds + .2, expire_connection, [conn])
                deadline.start()
                try:
                    with conn.makefile("rb") as stream:
                        action, body = read_request(stream)
                except (ValueError, RecursionError, OSError) as exc:
                    timeout = isinstance(exc, TimeoutError) or time.monotonic() - started > self.server.timeout_seconds
                    reason = "request_timeout" if timeout else "invalid_request"
                    code, record = guard.decide(peer, "invalid", {}, started, reason)
                else:
                    deadline.cancel()
                    code, record = guard.decide(peer, action, body, started)
                finally:
                    deadline.cancel()
                data = json.dumps(record, ensure_ascii=True).encode()
                header = (f"HTTP/1.1 {code} {http.client.responses[code]}\r\nContent-Type: application/json\r\n"
                          f"Content-Length: {len(data)}\r\nConnection: close\r\nCache-Control: no-store\r\n\r\n")
                try:
                    conn.sendall(header.encode("ascii") + data)
                except OSError:
                    pass
        except OSError:
            if peer is None:
                guard.decide("unknown", "handshake", {}, started, "tls_rejected")
            else:
                raise


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, address, directory, guard, timeout_seconds=3):
        if (directory / "key.pem").stat().st_mode & 0o077:
            raise ValueError("Guard private key must have mode 0600")
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
        ctx.num_tickets = 0
        ctx.load_cert_chain(directory / "cert.pem", directory / "key.pem")
        ctx.load_verify_locations(cafile=str(directory / "ca.pem"))
        # A missing cert only permits a logged 401. No unverified access to any operation.
        ctx.verify_mode = ssl.CERT_OPTIONAL
        self.context = ctx
        self.guard = guard
        self.timeout_seconds = timeout_seconds
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()


def main():
    parser = argparse.ArgumentParser(prog="ota-guardd", description=__doc__)
    parser.add_argument("--bind", required=True, type=ipaddress.IPv4Address)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--tls-dir", type=Path, required=True)
    parser.add_argument("--jetson", type=ipaddress.IPv4Address)
    parser.add_argument("--head-path")
    args = parser.parse_args()
    if args.bind.is_unspecified or args.bind.is_multicast:
        parser.error("bind a specific local address")
    upstream = None
    if args.jetson or args.head_path:
        if (not args.jetson or not args.jetson.is_private or args.jetson.is_loopback
                or args.jetson.is_unspecified or args.jetson.is_multicast
                or not re.fullmatch(r"/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_.-]*", args.head_path or "")
                or ".." in args.head_path):
            parser.error("verified private Jetson IP and fixed HEAD path required together")
        upstream = (str(args.jetson), args.head_path)
    with Server((str(args.bind), args.port), args.tls_dir, Guard(upstream)) as server:
        emit({"port": server.server_address[1]})
        server.serve_forever()


if __name__ == "__main__":
    main()
