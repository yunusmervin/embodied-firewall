"""Session-only, pinned SSH deployment. No system services or network changes."""
import base64
import http.client
import ipaddress
import json
import logging
import os
import shlex
import socket
import ssl
import subprocess
import tempfile
import threading
from pathlib import Path

from gateway.crypto.pki import create_ca, issue
from gateway.identity.registry import subject_dns

ROOT = Path(__file__).resolve().parents[1]
LOG = logging.getLogger(__name__)
# The transmitted package is fixed by this launcher, never supplied by an HTTP request.
BOOT = """
import sys, tempfile, base64, json, threading, os, signal, runpy
from pathlib import Path
os.umask(0o077)
def close(*args):
    raise SystemExit(0)
def watch():
    os.read(0, 1)
    os.kill(os.getpid(), signal.SIGTERM)
signal.signal(signal.SIGHUP, close)
signal.signal(signal.SIGTERM, close)
with tempfile.TemporaryDirectory(prefix='efw-monitor-',dir='/dev/shm') as d:
    package=json.loads(sys.stdin.buffer.readline(262144))
    for name,body in package.items():
        if name not in ('ota_guard.py','security_monitor.py','cert.pem','ca.pem','key.pem'):
            raise ValueError('unexpected file')
        (Path(d)/name).write_bytes(base64.b64decode(body, validate=True))
    os.chdir(d)
    threading.Thread(target=watch,daemon=True).start()
    sys.argv=sys.argv[1:]
    runpy.run_path(sys.argv[0],run_name='__main__')
"""


def private_ip(value):
    ip = ipaddress.IPv4Address(value)
    if not ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_multicast or ip.is_link_local:
        raise ValueError("verified LAN IPv4 required")
    return str(ip)


def ssh_command(source, ip):
    cmd = ["ssh", "-T", "-oBatchMode=yes", "-oStrictHostKeyChecking=yes", "-oUpdateHostKeys=no",
           "-oConnectTimeout=5", "-oServerAliveInterval=5", "-oServerAliveCountMax=2"]
    if source == "guard":
        known = os.getenv("EFW_RK_KNOWN_HOSTS", str(ROOT / "configs/local/rk3588_known_hosts"))
        identity = os.getenv("EFW_RK_IDENTITY", str(Path.home() / ".ssh/embodied_firewall_rk3588"))
        return cmd + ["-oUserKnownHostsFile=" + known, "-i", identity, "root@" + ip]
    known = os.getenv("EFW_JETSON_KNOWN_HOSTS", str(Path.home() / ".ssh/known_hosts"))
    if os.getenv("EFW_JETSON_IDENTITY"):
        cmd += ["-i", os.environ["EFW_JETSON_IDENTITY"]]
    return cmd + ["-oUserKnownHostsFile=" + known, "unitree@" + ip]


class Nodes:
    def __init__(self, receive, board, jetson=None, monitor_args=(), head_path=None):
        self.receive = receive
        self.board = private_ip(board)
        self.jetson = private_ip(jetson) if jetson else None
        if self.jetson == self.board:
            raise ValueError("Jetson and RK3588 must be distinct")
        self.monitor_args = monitor_args
        self.head_path = head_path
        self.port = None
        self.stop = threading.Event()
        self.children = {}
        self.threads = []
        self.tls = {}
        self.files = {}
        with tempfile.TemporaryDirectory(dir="/dev/shm") as tmp:
            ca = Path(tmp) / "ca"
            create_ca(ca)
            for name in ("ota-guard", "ota-admin", "ota-test", "anonymous"):
                directory = Path(tmp) / name
                if name == "ota-guard":
                    issue(ca, directory, "gateway", name)
                    self.files = {p.name: p.read_bytes() for p in directory.iterdir()}
                    continue
                ctx = ssl.create_default_context(cafile=str(ca / "ca.pem"))
                ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
                if name != "anonymous":
                    issue(ca, directory, "robot", name)
                    ctx.load_cert_chain(directory / "cert.pem", directory / "key.pem")
                self.tls[name] = ctx

    def start(self):
        for source in (["guard", "jetson"] if self.jetson else ["guard"]):
            t = threading.Thread(target=self._supervise, args=(source,), daemon=True)
            self.threads.append(t)
            t.start()

    def _supervise(self, source):
        board = source == "guard"
        script = ROOT / ("gateway/ota_guard.py" if board else "robot/security_monitor.py")
        args = ["--bind", self.board, "--tls-dir", "."] if board else list(self.monitor_args)
        if board and self.jetson and self.head_path:
            args += ["--jetson", self.jetson, "--head-path", self.head_path]
        files = dict(self.files) if board else {}
        files[script.name] = script.read_bytes()
        package = json.dumps({k: base64.b64encode(v).decode() for k,v in files.items()}).encode()
        cmd = ssh_command(source, self.board if board else self.jetson)
        cmd += [shlex.join(["python3", "-u", "-c", BOOT, script.name, *args])]
        delay = 1
        while not self.stop.is_set():
            try:
                with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
                    self.children[source] = proc
                    try:
                        proc.stdin.write(package + b"\n")
                        proc.stdin.flush()
                        if board:
                            port = json.loads(proc.stdout.readline(256))["port"]
                            if type(port) != int or not 0 < port < 65536:
                                raise ValueError("invalid port")
                            self.port = port
                            LOG.info("RK3588 Guard %s:%d", self.board, port)
                        while not self.stop.is_set():
                            line = proc.stdout.readline(16385)
                            if not line or len(line) > 16384:
                                break
                            self.receive(source, json.loads(line))
                            delay = 1
                    finally:
                        if board:
                            self.port = None
                        proc.stdin.close()
                        try:
                            proc.wait(3)
                        except subprocess.TimeoutExpired:
                            proc.terminate()
            except (ValueError, KeyError, TypeError, OSError, RecursionError) as error:
                LOG.warning("%s channel unavailable (%s)", source, type(error).__name__)
            self.stop.wait(delay)
            delay = min(delay * 2, 30)

    def close(self):
        self.stop.set()
        for proc in list(self.children.values()):
            if proc.poll() is None:
                proc.stdin.close()
        for t in self.threads:
            t.join(7)

    def call(self, action, body=None, identity="ota-admin"):
        port = self.port
        if not port:
            raise ConnectionError("Guard unavailable")
        payload = json.dumps(body, ensure_ascii=False).encode() if body is not None else b""
        header = (f'{"POST" if body is not None else "GET"} /{action} HTTP/1.1\r\nHost: {self.board}\r\n'
                  f'Content-Type: application/json\r\nContent-Length: {len(payload)}\r\nConnection: close\r\n\r\n')
        with socket.create_connection((self.board, port), timeout=4) as sock:
            with self.tls[identity].wrap_socket(sock, server_hostname=subject_dns("gateway","ota-guard")) as tls:
                tls.sendall(header.encode("ascii") + payload)
                with http.client.HTTPResponse(tls) as response:
                    response.begin()
                    return response.status, json.loads(response.read(16384))
