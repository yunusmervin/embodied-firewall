"""Passive Jetson telemetry for an authenticated SSH channel (Python 3.8+).

The launcher verifies the host identity, attaches the run ID and reconnects.
Log counters count complete new records since this process attached. No line,
command output, credential or client IP is ever sent. Unknowns remain null.
"""

import argparse
import fcntl
import json
import os
import queue
import re
import socket
import stat
import struct
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

PERIOD = 3
MAX_LOG_BYTES = 65536
AUDIT_FAILURE = re.compile(
    rb"\btype=(?:AVC|USER_AVC)\b.*\bdenied\b|"
    rb"\btype=(?:USER_AUTH|USER_ACCT|USER_CMD|USER_LOGIN)\b.*\bres=failed\b"
)


class LogCounter:
    """Track one approved append-only regular file, with bounded work per poll."""

    def __init__(self, path, pattern=None):
        self.path, self.pattern = path, pattern
        self.inode = None
        self.position = self.count = 0
        self.fragment = b""

    def poll(self):
        if not self.path:
            return None
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb", buffering=0) as stream:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode):
                    return None
                inode = info.st_dev, info.st_ino
                if self.inode is None:
                    self.position = info.st_size
                elif self.inode != inode or info.st_size < self.position:
                    self.position, self.fragment = 0, b""
                self.inode = inode
                stream.seek(self.position)
                chunk = stream.read(MAX_LOG_BYTES)
                self.position += len(chunk)
        except OSError:
            return None
        if self.pattern is None:
            self.count += chunk.count(b"\n")
        else:
            lines = (self.fragment + chunk).split(b"\n")
            self.fragment = lines.pop()[-2048:]
            self.count += sum(1 for row in lines if self.pattern.search(row))
        return self.count


def ota_sockets(proc):
    """Count only local port 80 listeners and established TCP connections."""
    listening, established = False, 0
    try:
        for name in ("tcp", "tcp6"):
            try:
                stream = (proc / "net" / name).open()
            except FileNotFoundError:
                if name == "tcp6" and not (proc / "net/if_inet6").exists():
                    continue
                raise
            with stream:
                next(stream)
                for line in stream:
                    parts = line.split()
                    if parts[1].endswith(":0050"):
                        listening |= parts[3] == "0A"
                        established += int(parts[3] == "01")
        return listening, established
    except (IndexError, StopIteration, OSError):
        return None, None


def address(name):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            data = fcntl.ioctl(sock, 0x8915, struct.pack("256s", name.encode("ascii")))
            return socket.inet_ntoa(data[20:24])
    except OSError:
        return None


def interfaces(root):
    out = dict(wifi=None, ethernet=None, ip=None, network_bytes=None)
    try:
        devices = sorted(root.iterdir())
    except OSError:
        return out
    for dev in devices:
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,15}", dev.name):
            continue
        if (dev / "wireless").exists() or dev.name.startswith("wl"):
            key = "wifi"
        elif dev.name.startswith(("eth", "en")):
            key = "ethernet"
        else:
            continue
        try:
            status = (dev / "operstate").read_text().strip()
            if status in {"up", "down", "dormant", "unknown", "lowerlayerdown"}:
                entry = dev.name + " " + status
                out[key] = (out[key] + ", " + entry if out[key] else entry)[:150]
                if key == "wifi" and status == "up" and not out["ip"]:
                    out["ip"] = address(dev.name)
            traffic = sum(int((dev / "statistics" / name).read_text()) for name in ("rx_bytes", "tx_bytes"))
            out["network_bytes"] = (out["network_bytes"] or 0) + traffic
        except (OSError, ValueError):
            continue
    return out


def read_status(args):
    try:
        return subprocess.check_output(args, stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       timeout=2).decode("utf-8").strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def behavior(tool, interface):
    if not tool:
        return None
    text = read_status([str(tool), interface, "--timeout", "1.5"])
    try:
        state = json.loads(text.splitlines()[-1])
    except (IndexError, ValueError, RecursionError):
        return None
    if not isinstance(state, dict) or state.get("ok") is not True or state.get("available") is not True:
        return None
    age = state.get("state_age_ms")
    if type(age) not in (float, int) or not 0 <= age <= 500:
        return None
    if state.get("stationary") is False:
        return "运动中"
    if state.get("stationary") is True:
        if state.get("standing") is True:
            return "站立 · 静止"
        if state.get("standing") is False:
            return "非站立 · 静止"
    return None


class Monitor:
    def __init__(self, args, proc=Path("/proc"), net=Path("/sys/class/net")):
        self.args, self.proc, self.net = args, proc, net
        self.access = LogCounter(args.access_log)
        self.audit = LogCounter(args.audit_log, AUDIT_FAILURE)
        self.previous = None

    def resources(self):
        result = dict(cpu_percent=None, memory_percent=None, uptime=None)
        try:
            with (self.proc / "stat").open() as stream:
                ticks = list(map(int, stream.readline().split()[1:9]))
            idle, total = ticks[3] + ticks[4], sum(ticks)
            if self.previous and total > self.previous[1]:
                usage = 1 - (idle - self.previous[0]) / (total - self.previous[1])
                result["cpu_percent"] = round(max(0, min(1, usage)) * 100, 2)
            self.previous = idle, total
        except (OSError, ValueError, IndexError):
            pass
        try:
            rows = (self.proc / "meminfo").read_text().splitlines()
            mem = {row.split()[0]: int(row.split()[1]) for row in rows if row.startswith(("MemTotal:", "MemAvailable:"))}
            result["memory_percent"] = round(100 * (1 - mem["MemAvailable:"] / mem["MemTotal:"]), 2)
        except (OSError, ValueError, IndexError, KeyError, ZeroDivisionError):
            pass
        try:
            result["uptime"] = int(float((self.proc / "uptime").read_text().split()[0]))
        except (OSError, ValueError, IndexError, OverflowError):
            pass
        return result

    def sample(self):
        service = None
        if self.args.service_name:
            status = read_status(["systemctl", "show", "--property=ActiveState", "--value", self.args.service_name])
            if status in {"active", "inactive", "activating", "deactivating", "failed", "reloading"}:
                service = status
        observed = behavior(self.args.status_tool, self.args.interface)
        listening, connections = ota_sockets(self.proc)
        details = dict(ota_listening=listening, connections=connections, ota_service=service,
                       behavior=observed, task=None, access_count=self.access.poll(),
                       system_events=self.audit.poll(), **self.resources(), **interfaces(self.net))
        return dict(timestamp=datetime.now(timezone.utc).isoformat(), event_id=uuid.uuid4().hex,
                    device_id="go2-real", event_type="telemetry", result="online", details=details)


def publish(samples):
    while True:
        print(json.dumps(samples.get(), ensure_ascii=True, allow_nan=False), flush=True)


def sample_loop(monitor, samples):
    while True:
        start = time.monotonic()
        item = monitor.sample()
        if samples.full():
            try:
                samples.get_nowait()  # retain the most recent snapshots under backpressure
            except queue.Empty:
                pass
        samples.put_nowait(item)
        time.sleep(max(0, PERIOD - (time.monotonic() - start)))


def arguments(argv=None):
    parser = argparse.ArgumentParser(prog="robot-security-monitor", description=__doc__)
    parser.add_argument("--access-log", type=Path)
    parser.add_argument("--audit-log", type=Path)
    parser.add_argument("--service-name")
    parser.add_argument("--status-tool", type=Path)
    parser.add_argument("--interface")
    args = parser.parse_args(argv)
    for path in (args.access_log, args.audit_log, args.status_tool):
        if path is not None and (not path.is_absolute() or ".." in path.parts):
            parser.error("verified absolute paths required")
    if args.service_name is not None and not re.fullmatch(r"[a-zA-Z0-9][A-Za-z0-9_.@-]{0,90}\.service", args.service_name):
        parser.error("expected a verified systemd .service name")
    if args.status_tool is not None or args.interface is not None:
        if not args.status_tool or args.status_tool.name != "robot_state" or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_.-]{0,14}", args.interface or ""):
            parser.error("verified robot_state path and interface required together")
    return args


def main():
    monitor = Monitor(arguments())
    samples = queue.Queue(maxsize=8)
    threading.Thread(target=sample_loop, args=(monitor, samples), daemon=True).start()
    try:
        publish(samples)
    except BrokenPipeError:
        # Do not retry a dead carrier or leak a traceback into the SSH channel.
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())


if __name__ == "__main__":
    main()
