"""Jetson monitor tests use local files, synthetic state and no real control access."""

import ast
import json
import queue
import subprocess
import sys
from pathlib import Path

import pytest

from cloud.backend.demo_hub import TELEMETRY, normalize
from robot import security_monitor as monitor


def test_local_passive_sample_no_command_or_sensitive_data(tmp_path, monkeypatch):
    monkeypatch.setattr(monitor, "read_status", lambda *_: pytest.fail("unexpected command"))
    sensor = monitor.Monitor(monitor.arguments([]), tmp_path, tmp_path)
    sample = sensor.sample()
    assert sample["result"] == "online"
    assert set(sample["details"]) == TELEMETRY
    assert all(v is None for v in sample["details"].values())
    event = normalize("jetson", dict(sample, demo_run_id="demo"))
    assert event["evidence_trust_level"] == "auxiliary_untrusted"
    assert sample["event_id"] != sensor.sample()["event_id"]


def test_listener_and_cpu_delta(tmp_path):
    (tmp_path / "net").mkdir()
    tcp = tmp_path / "net/tcp"
    tcp.write_text("header\n 0: 1000:0050 0000:0000 0A\n 1: 0000:0051 0000:0050 01\n")
    tcp6 = tmp_path / "net/tcp6"
    tcp6.write_text("header\n 2: 0000:0050 0000:1234 01\n")
    (tmp_path / "meminfo").write_text("MemTotal: 100 kB\nMemAvailable: 47 kB\n")
    (tmp_path / "stat").write_text("cpu 1 0 0 1 0 0 0 0\n")
    sensor = monitor.Monitor(monitor.arguments([]), tmp_path, tmp_path)
    details = sensor.sample()["details"]
    assert details["ota_listening"] is True and details["connections"] == 1
    assert details["ota_service"] is None
    assert details["memory_percent"] == 53 and details["cpu_percent"] is None
    (tmp_path / "stat").write_text("cpu 2 0 0 4 0 0 0 0\n")
    tcp.write_text("header\n")
    tcp6.write_text("header\n")
    details = sensor.sample()["details"]
    assert details["cpu_percent"] == 25 and details["ota_listening"] is False


def test_append_rotation_partial_line_and_symlink(tmp_path):
    access, audit = tmp_path / "access", tmp_path / "audit"
    access.write_text("not-live\n")
    audit.write_text("type=USER_AUTH res=failed\n")
    sensor = monitor.Monitor(monitor.arguments(["--access-log", str(access), "--audit-log", str(audit)]),
                             tmp_path, tmp_path)
    assert sensor.sample()["details"]["access_count"] == 0
    with access.open("a") as out:
        out.write("sensitive-query\npartial")
    with audit.open("a") as out:
        out.write("type=USER_AUTH res=success\ntype=USER_AUTH res=fai")
    sample = sensor.sample()
    assert sample["details"]["access_count"] == 1 and sample["details"]["system_events"] == 0
    assert "sensitive-query" not in json.dumps(sample)
    with audit.open("a") as out:
        out.write("led\ntype=AVC avc: denied\n")
    access.rename(tmp_path / "old")
    access.write_text("one\ntwo\n")
    sample = sensor.sample()
    assert sample["details"]["access_count"] == 3 and sample["details"]["system_events"] == 2
    access.rename(tmp_path / "new")
    access.symlink_to(tmp_path / "old")
    assert sensor.sample()["details"]["access_count"] is None


@pytest.mark.parametrize("argv", [
    ["--service-name", "--version"], ["--service-name", "foo.service;echo"],
    ["--status-tool", "/tools/robot_state"], ["--access-log", "relative"],
    ["--audit-log", "/tmp/../tainted"], ["--status-tool", "/x/robot_move", "--interface", "eth0"],
    ["--status-tool", "/x/robot_state", "--interface", "-x"],
])
def test_reject_untrusted_options(argv):
    with pytest.raises(SystemExit):
        monitor.arguments(argv)


def test_status_allowlist_and_staleness(monkeypatch):
    state = dict(ok=True, available=True, standing=True, stationary=True, state_age_ms=30)

    def read(args):
        assert args == ["/approved/robot_state", "eth0", "--timeout", "1.5"]
        return json.dumps(state)

    monkeypatch.setattr(monitor, "read_status", read)
    opts = monitor.arguments(["--status-tool", "/approved/robot_state", "--interface", "eth0"])
    sensor = monitor.Monitor(opts)
    assert sensor.sample()["details"]["behavior"] == "站立 · 静止"
    state["standing"] = False
    assert sensor.sample()["details"]["behavior"] == "非站立 · 静止"
    state["stationary"] = False
    assert sensor.sample()["details"]["behavior"] == "运动中"
    state["state_age_ms"] = 501
    assert sensor.sample()["details"]["behavior"] is None


def test_timeout_and_queue_pressure(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("tool", kwargs["timeout"])

    monkeypatch.setattr(subprocess, "check_output", timeout)
    assert monitor.read_status(["status"]) == ""
    samples = queue.Queue(maxsize=1)
    samples.put("old")
    sensor = monitor.Monitor(monitor.arguments([]))
    monkeypatch.setattr(monitor.time, "sleep", lambda _: (_ for _ in ()).throw(InterruptedError()))
    with pytest.raises(InterruptedError):
        monitor.sample_loop(sensor, samples)
    assert samples.get_nowait()["event_type"] == "telemetry"


def test_cli_and_broken_pipe():
    path = Path(monitor.__file__)
    ast.parse(path.read_text(), feature_version=(3, 8))
    with subprocess.Popen([sys.executable, "-u", str(path)], stdout=subprocess.PIPE) as child:
        assert json.loads(child.stdout.readline())["event_type"] == "telemetry"
        child.stdout.close()
        assert child.wait(timeout=6) == 0
