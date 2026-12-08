"""Measure application command latency and process resources in one HIL run."""

import json
import os
import re
import statistics
import subprocess
import time
import urllib.request
from pathlib import Path

from harness.acceptance.hil import DEVICE, LOOPBACK_HTTP, online_state, operator_headers, ssh_arguments, wait_until


def counters(output):
    lines = output.splitlines()
    match = re.match(r"\d+ \(.+\) (.*)", lines[0])
    if not match:
        raise RuntimeError("invalid process counters")
    fields = match[1].split()
    rss = re.search(r"^VmRSS:\s+(\d+) kB$", output, re.M)
    if not rss:
        raise RuntimeError("process RSS unavailable")
    return int(fields[11]) + int(fields[12]), int(rss[1])


def local_counters(pid):
    return counters((Path(f"/proc/{pid}/stat").read_text() + "\n"
                     + Path(f"/proc/{pid}/status").read_text()))


def board_counters(pid, args):
    result = subprocess.run([*ssh_arguments(args), f"cat /proc/{pid}/stat /proc/{pid}/status"],
                            capture_output=True, text=True, timeout=8, check=True)
    return counters(result.stdout)


def percentile(values, fraction):
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    lower = int(index)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


def benchmark(url, token, cloud_pid, board_log, container, args):
    wait_until(lambda: online_state(url, token), timeout=25, label="Go2 benchmark state")
    match = re.search(r"gateway-bootstrap pid=(\d+)", board_log.read_text())
    if not match:
        raise RuntimeError("gateway benchmark PID unavailable")
    gateway_pid = int(match[1])
    for _ in range(4):
        command(url, token)
    before_cloud = local_counters(cloud_pid)
    before_board = board_counters(gateway_pid, args)
    samples = []
    bytes_total = 0
    start = time.monotonic()
    for _ in range(40):
        elapsed, size = command(url, token)
        samples.append(round(elapsed, 3))
        bytes_total += size
    duration = time.monotonic() - start
    after_cloud = local_counters(cloud_pid)
    after_board = board_counters(gateway_pid, args)
    docker = subprocess.run(["docker", "stats", "--no-stream", "--format", "{{.CPUPerc}}|{{.MemUsage}}", container],
                            capture_output=True, text=True, timeout=8, check=True).stdout.strip()
    metrics = {
        "mode": "mTLS" if token else "plaintext-lab", "target": "real-rk3588+gazebo",
        "count": len(samples), "rtt_ms": samples,
        "p50_ms": round(percentile(samples, .50), 3),
        "p95_ms": round(percentile(samples, .95),
                         3), "p99_ms": round(percentile(samples, .99), 3),
        "mean_ms": round(statistics.mean(samples), 3),
        "elapsed_s": round(duration, 3), "response_payload_bytes": bytes_total,
        "responses_per_s": round(len(samples) / duration, 3),
        "response_payload_bytes_per_s": round(bytes_total / duration, 3),
        "cloud_cpu_ticks_delta": after_cloud[0] - before_cloud[0],
        "cloud_rss_kib_peak_sample": max(before_cloud[1], after_cloud[1]),
        "gateway_cpu_ticks_delta": after_board[0] - before_board[0],
        "gateway_rss_kib_peak_sample": max(before_board[1], after_board[1]),
        "simulator_docker_snapshot": docker,
    }
    print("PERF_JSON " + json.dumps(metrics, separators=(",", ":")), flush=True)


def command(url, token):
    request = urllib.request.Request(url + DEVICE + "/commands",
                                     data=b'{"action":"status"}',
                                     headers={"Content-Type": "application/json", **operator_headers(token)})
    start = time.monotonic()
    with LOOPBACK_HTTP.open(request, timeout=6) as response:
        body = response.read()
    elapsed = (time.monotonic() - start) * 1000
    result = json.loads(body)
    if result.get("ok") is not True:
        raise RuntimeError(f"benchmark status failed: {result.get('error')}")
    return elapsed, len(body)
