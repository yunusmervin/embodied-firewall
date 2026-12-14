"""Verify the Go2 controls through the real ARM64 gateway in a temporary lab run."""

import argparse
import io
import ipaddress
import json
import re
import shlex
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
import zipfile
from contextlib import ExitStack
from pathlib import Path

from harness.preflight.check import ssh_arguments

ROOT = Path(__file__).resolve().parents[2]
DEVICE = "/devices/go2-sim"
LOOPBACK_HTTP = urllib.request.build_opener(urllib.request.ProxyHandler({}))
BOOTSTRAP = """
import io
import os
import runpy
import signal
import sys
import tempfile
import threading
import zipfile

def stop(*_):
    raise SystemExit(0)

for signum in (signal.SIGTERM, signal.SIGHUP, signal.SIGALRM):
    signal.signal(signum, stop)
signal.alarm(int(sys.argv.pop(1)))

source = sys.stdin.buffer
size = int.from_bytes(source.read(4), 'big')
package = source.read(size)
if not size or len(package) != size:
    raise RuntimeError('incomplete gateway package')

def watch_disconnect():
    os.read(source.fileno(), 1)
    os.kill(os.getpid(), signal.SIGTERM)

threading.Thread(target=watch_disconnect, daemon=True).start()
with tempfile.TemporaryDirectory(prefix='efw-hil-') as work:
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        archive.extractall(work)
    for name in ("key.pem", "identities.db"):
        path = os.path.join(work, "tls", name)
        if os.path.isfile(path):
            os.chmod(path, 0o600)
    sys.path.insert(0, work)
    print('gateway-bootstrap pid=' + str(os.getpid()), flush=True)
    sys.argv = ['gateway', *(os.path.join(work, value[2:]) if value.startswith('./') else value for value in sys.argv[1:])]
    runpy.run_module('gateway.transport.service', run_name='__main__')
"""


def gateway_binary(secure_directory=None):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as package:
        for name in ("protocols/efw.py", "protocols/go2_onboard.py", "gateway/transport/service.py", "gateway/audit/events.py",
                     "gateway/crypto/transport.py", "gateway/identity/registry.py", "gateway/policy/rules.py"):
            package.write(ROOT / name, name)
        if secure_directory:
            for name in ("cert.pem", "key.pem", "ca.pem", "identities.db"):
                package.write(secure_directory / "gateway" / name, "tls/" + name)
            package.write(ROOT / "configs/policy.example.json", "policy.json")
    archive = data.getvalue()
    return len(archive).to_bytes(4, "big") + archive


def wsl_ip(board):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
        route.connect((board, 22))
        return route.getsockname()[0]


def process(command, path, *, stdin=None, append=False):
    with path.open("ab" if append else "wb") as log:
        return subprocess.Popen(command, cwd=ROOT, stdin=stdin, stdout=log, stderr=subprocess.STDOUT)


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=6)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def close_gateway(process):
    process.stdin.close()
    try:
        result = process.wait(timeout=6)
    except subprocess.TimeoutExpired:
        stop(process)
        raise RuntimeError("board process did not acknowledge termination")
    if result != 0:
        raise RuntimeError(f"board process exited with status {result}")


def wait_until(check, *, timeout=12, label):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(.12)
    raise RuntimeError(f"timed out waiting for {label}")


def api_url(log):
    match = re.search(r"Uvicorn running on (http://127\.0\.0\.1:\d+)", log.read_text(errors="replace"))
    return match[1] if match else None


def gateway_address(board, log, *, local_gateway=False):
    arch = r"[\w-]+" if local_gateway else "aarch64"
    output = log.read_text(errors="replace")
    match = re.search(r"gateway listening on \('" + re.escape(board) + r"', (\d+)\) arch=" + arch, output)
    return int(match[1]) if match else None


def operator_headers(token):
    return {"Authorization": f"Bearer {token}"} if token else {}


def get_state(url, token):
    request = urllib.request.Request(url + DEVICE, headers=operator_headers(token))
    with LOOPBACK_HTTP.open(request, timeout=3) as response:
        return json.load(response)


def issue(url, payload, requests, token):
    request = urllib.request.Request(
        url + DEVICE + "/commands", data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", **operator_headers(token)},
    )
    start = time.monotonic()
    with LOOPBACK_HTTP.open(request, timeout=7) as response:
        result = json.load(response)
    latency = (time.monotonic() - start) * 1000
    print(f"request_id={result['request_id']} action={payload['action']} ok={result['ok']} rtt_ms={latency:.1f}", flush=True)
    if not result["ok"]:
        raise RuntimeError(f"{payload['action']} failed: {result['error']}")
    requests.append(result["request_id"])
    return result["state"]


def online_state(url, token):
    try:
        response = get_state(url, token)
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, TimeoutError, ConnectionError):
        return None
    return response["state"] if response["online"] else None


def stand_reached(url, token):
    state = online_state(url, token)
    if state and all(abs(value - .75) < .07
                     for name, value in state["joint_positions_rad"].items() if name.endswith("_thigh_joint")):
        return sum(name.endswith("_thigh_joint") for name in state["joint_positions_rad"]) == 4
    return False


def settle(url, token):
    state = online_state(url, token)
    return state if state and abs(state["velocity_mps"]["x"]) < .03 and abs(state["yaw_rate_radps"]) < .05 else None


def verify_controls(url, token):
    snapshot = wait_until(lambda: online_state(url, token), timeout=22, label="Go2 status via board")
    if len(snapshot["joint_positions_rad"]) != 12:
        raise RuntimeError("expected official Go2 12-joint state")
    print("Go2 status online through RK3588; 12 joints", flush=True)
    requests = []
    issue(url, {"action": "stand"}, requests, token)
    wait_until(lambda: stand_reached(url, token), label="Go2 stand pose")
    before = issue(url, {"action": "status"}, requests, token)
    issue(url, {"action": "move", "x": .25, "y": 0, "yaw": 0, "duration_ms": 900}, requests, token)
    issue(url, {"action": "stop"}, requests, token)
    after = wait_until(lambda: settle(url, token), label="Go2 stopped")
    delta_x = after["position_m"]["x"] - before["position_m"]["x"]
    if delta_x < .12:
        raise RuntimeError(f"insufficient movement: {delta_x:.3f} m")
    print(f"Gazebo actual displacement_x_m={delta_x:.3f}; stopped_x_mps={after['velocity_mps']['x']:.3f}", flush=True)
    return requests


def docker_stop(name):
    subprocess.run(["docker", "stop", "-t", "6", name], capture_output=True, timeout=12, check=False)


def verify_secure_denials(url, token):
    try:
        get_state(url, None)
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise
    else:
        raise RuntimeError("missing operator token was accepted")

    denied = {"action": "move", "x": .4, "y": 0, "yaw": 0, "duration_ms": 100}
    request = urllib.request.Request(url + DEVICE + "/commands", data=json.dumps(denied).encode(),
                                     headers={"Content-Type": "application/json", **operator_headers(token)})
    with LOOPBACK_HTTP.open(request, timeout=7) as response:
        result = json.load(response)
    if result.get("ok") is not False or result.get("error") != "denied":
        raise RuntimeError("out-of-policy move was not denied")
    print(f"PASS operator token required; policy denied request_id={result['request_id']}", flush=True)
    return result["request_id"]


def provision(directory):
    from gateway.crypto.pki import create_ca, issue, write_new
    from gateway.identity.registry import Registry

    ca = directory / "ca"
    create_ca(ca)
    peers = {role: (device_id, issue(ca, directory / role, role, device_id))
             for role, device_id in (("cloud", "cloud"), ("gateway", "rk3588"), ("robot", "go2-sim"))}
    for role in peers:
        db = Registry(directory / role / "identities.db")
        db.initialize()
        for name, (device_id, fingerprint) in peers.items():
            db.bind(name, device_id, fingerprint)
    token = secrets.token_urlsafe(36)
    write_new(directory / "operator.token", token.encode("ascii"), 0o600)
    return token


def run(args, logdir, *, dashboard_viewer=None):
    board = args.rk_host
    local_gateway = getattr(args, "local_gateway", False)
    local = board if local_gateway else wsl_ip(board)
    print("Local simulation (WSL gateway)" if local_gateway else f"WSL {local}; RK3588 {board}; cloud link TCP/{args.cloud_port}", flush=True)
    cloud_log, board_log, robot_log = (logdir / f"{name}.txt" for name in ("cloud", "gateway", "adapter"))
    with ExitStack() as cleanup:
        tls, token = None, None
        cloud_mode = ["--lab-plaintext"]
        board_mode = ["--lab-plaintext"]
        if args.secure:
            tls = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix="efw-pki-")))
            token = provision(tls)
            cloud_mode = ["--tls-dir", str(tls / "cloud"), "--api-token-file", str(tls / "operator.token")]
            board_mode = ["--tls-dir", "./tls", "--policy", "./policy.json"]
        if args.dashboard or args.open_dashboard:
            from gateway.crypto.pki import issue as issue_certificate, write_new
            import shutil

            admin = secrets.token_urlsafe(36)
            write_new(tls / "admin.token", admin.encode(), 0o600)
            if args.dashboard or args.open_dashboard:
                issue_certificate(tls / "ca", tls / "robot-next", "robot", "go2-sim")
                shutil.copy2(tls / "robot/identities.db", tls / "robot-next/identities.db")
            cloud_mode += ["--management-db", str(tls / "management.db"),
                           "--admin-token-file", str(tls / "admin.token"),
                           "--robot-certificate", str(tls / "robot/cert.pem"),
                           "--baseline-policy", str(ROOT / "configs/policy.example.json")]
            if args.open_dashboard:
                (tls / "rotation").mkdir(mode=0o700)
                cloud_mode += ["--staged-robot-certificate", str(tls / "robot-next/cert.pem"),
                               "--demo-rotation-dir", str(tls / "rotation")]
        frames = None
        if args.rviz_stream:
            frames = tls / "frames"
            frames.mkdir(mode=0o700)
            cloud_mode += ["--rviz-frame", str(frames / "rviz.jpg")]
        cloud_host = "127.0.0.1" if dashboard_viewer else local
        cloud_peer = "127.0.0.1" if dashboard_viewer else board
        cloud = process([
            sys.executable, "-m", "cloud.backend.hil", *cloud_mode, "--gateway-bind", cloud_host,
            "--gateway-ip", cloud_peer, "--gateway-port", str(args.cloud_port), "--api-port", "0",
        ], cloud_log)
        cleanup.callback(stop, cloud)
        url = wait_until(lambda: api_url(cloud_log), label="loopback API")

        name = "efw-hil-" + uuid.uuid4().hex[:10]
        network = "bridge"
        robot_ip = local
        if local_gateway:
            # Reserve a bridge address before starting the gateway's peer IP check.
            holder = name + "-net"
            subprocess.run(["docker", "run", "--rm", "-d", "--name", holder, "--network", "bridge",
                            "--entrypoint", "/bin/sleep", "embodied-firewall/simulation:gazebo", "infinity"],
                           check=True, stdout=subprocess.DEVNULL)
            cleanup.callback(docker_stop, holder)
            network = "container:" + holder
            board, robot_ip = subprocess.check_output([
                "docker", "inspect", "-f", "{{.NetworkSettings.Networks.bridge.Gateway}} {{.NetworkSettings.Networks.bridge.IPAddress}}",
                holder], text=True).split()
        options = [*board_mode, "--listen-ip", board, "--robot-ip", robot_ip,
                   "--cloud-ip", cloud_host, "--cloud-port", str(args.cloud_port)]
        gateway_timeout = 0 if args.keep_open else (1300 if args.open_dashboard else 150)
        command = "PYTHONDONTWRITEBYTECODE=1 " + shlex.join(
            ["python3", "-u", "-c", BOOTSTRAP, str(gateway_timeout), *options]
        )
        ssh = [] if local_gateway else ssh_arguments(args)
        if dashboard_viewer:
            port = args.cloud_port
            ssh[1:1] = ["-oClearAllForwardings=no", "-oExitOnForwardFailure=yes",
                        "-R", f"127.0.0.1:{port}:127.0.0.1:{port}"]
        gateway_cmd = [sys.executable, "-u", "-c", BOOTSTRAP, str(gateway_timeout), *options] if local_gateway else [*ssh, command]
        gateway = process(gateway_cmd, board_log, stdin=subprocess.PIPE)
        cleanup.callback(close_gateway, gateway)
        gateway.stdin.write(gateway_binary(tls))
        gateway.stdin.flush()
        port = wait_until(lambda: gateway_address(board, board_log, local_gateway=local_gateway), label="gateway listener")

        docker = [
            "docker", "run", "--rm", "--init", "--name", name, "--network", network,
            "--env", "ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST", "--env", "PYTHONUNBUFFERED=1",
            "--env", "PYTHONPATH=/workspace",
        ]
        for source, target in (
            (ROOT / "protocols", "/workspace/protocols"), (ROOT / "simulation", "/simulation"),
            (ROOT / "gateway", "/workspace/gateway"),
            (ROOT / "simulation/robot_adapter", "/workspace/simulation/robot_adapter"),
            (ROOT / ".run/go2-assets", "/go2-assets"),
            (ROOT / "harness/acceptance/hil_sim.py", "/hil_sim.py"),
        ):
            docker += ["--mount", f"type=bind,source={source},target={target},readonly"]
        if tls:
            docker += ["--mount", f"type=bind,source={tls / 'robot'},target=/efw-tls,readonly"]
        if args.open_dashboard:
            for source, target in (("rotation", "/efw-rotation"), ("robot-next", "/efw-tls-next")):
                docker += ["--mount", f"type=bind,source={tls / source},target={target},readonly"]
        docker += ["embodied-firewall/simulation:gazebo", "python3", "/hil_sim.py", board, str(port)]
        if tls:
            docker += ["--secure"]
        simulator = process(docker, robot_log)
        cleanup.callback(stop, simulator)
        cleanup.callback(docker_stop, name)
        if frames is not None:
            wait_until(lambda: subprocess.run(["docker", "inspect", name], capture_output=True).returncode == 0,
                       label="simulation container")
            viewer = process([str(ROOT / "simulation/gui/stream_rviz.sh"), name, str(frames)],
                             logdir / "rviz-stream.txt")
            cleanup.callback(stop, viewer)
            cleanup.callback(docker_stop, name + "-rviz-stream")
        requests = []
        denied = None
        if args.open_dashboard:
            from harness.acceptance.dashboard_live import open_dashboard

            viewer = dashboard_viewer or open_dashboard
            viewer(url, admin if args.dashboard_admin else token, duration=None if args.keep_open else 1200,
                           administrator=args.dashboard_admin, **({} if dashboard_viewer else {"rviz": args.rviz_stream}))
        elif args.benchmark:
            from harness.acceptance.performance import benchmark

            benchmark(url, token, cloud.pid, board_log, name, args)
        elif args.recovery:
            wait_until(lambda: online_state(url, token), timeout=25, label="initial Go2 recovery state")
            docker_stop(name)
            stop(simulator)
            wait_until(lambda: get_state(url, token)["online"] is False,
                       timeout=12, label="offline state after adapter interruption")
            offline = urllib.request.Request(
                url + DEVICE + "/commands", data=b'{"action":"move","x":0.2,"y":0,"yaw":0,"duration_ms":200}',
                headers={"Content-Type": "application/json", **operator_headers(token)},
            )
            with LOOPBACK_HTTP.open(offline, timeout=6) as response:
                rejected = json.load(response)
            if rejected.get("ok") is not False or rejected.get("error") != "offline":
                raise RuntimeError("offline move was not rejected")
            print(f"PASS disconnected robot detected; offline move rejected request_id={rejected['request_id']}", flush=True)
            resumed = process(docker, robot_log, append=True)
            cleanup.callback(stop, resumed)
            wait_until(lambda: online_state(url, token), timeout=25, label="Go2 session recovery")
            snapshot = issue(url, {"action": "stand"}, requests, token)
            if len(snapshot["joint_positions_rad"]) != 12:
                raise RuntimeError("reconnected Go2 lacks joint state")
            print("PASS robot re-authenticated through RK3588; 12 joints; stand command succeeded", flush=True)
        elif args.dashboard:
            from harness.acceptance.dashboard import browser_workflow

            def restart_rotated():
                docker_stop(name)
                stop(simulator)
                rotated = name + "-rotated"
                options = [rotated if value == name else value.replace(
                    str(tls / "robot") + ",target=/efw-tls", str(tls / "robot-next") + ",target=/efw-tls"
                ) for value in docker]
                child = process(options, robot_log, append=True)
                cleanup.callback(stop, child)
                cleanup.callback(docker_stop, rotated)

            screenshot = ROOT / ".run/g4-dashboard.png"
            requests = browser_workflow(url, token, admin, tls / "robot-next/cert.pem", restart_rotated, screenshot)
        else:
            requests = verify_controls(url, token)
            denied = verify_secure_denials(url, token) if token else None
    if denied:
        if denied in robot_log.read_text() or denied not in board_log.read_text():
            raise RuntimeError("denial was not enforced and logged at the gateway")
        print("PASS denied request audited without reaching the Go2 adapter", flush=True)
    return requests


def report(logdir):
    for name in ("cloud", "gateway", "adapter"):
        path = logdir / f"{name}.txt"
        if not path.is_file():
            continue
        lines = path.read_text(errors="replace").splitlines()
        if name == "cloud":
            lines = [line for line in lines if line.startswith(("cloud ", "efw.audit "))]
        if name == "adapter":
            lines = [line for line in lines if line.startswith(("adapter ", "efw.audit ")) or "Error" in line
                     or "Traceback" in line or "failed" in line.lower()]
        print(f"--- {name} ---", flush=True)
        for line in lines[-32:]:
            print(line, flush=True)


def verify_correlation(logdir, requests):
    for name, marker in (("cloud", "received"), ("gateway", "result"), ("adapter", "result")):
        output = (logdir / f"{name}.txt").read_text()
        for request in requests:
            if f"{name} {marker} request_id={request} ok=True" not in output:
                raise RuntimeError(f"missing result correlation in {name}: {request}")
    print(f"Correlated {len(requests)} successful request IDs across all three nodes", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rk-host", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--rk-user", default="root")
    parser.add_argument("--rk-port", type=int, default=22)
    parser.add_argument("--rk-identity", type=Path, required=True)
    parser.add_argument("--cloud-port", type=int, default=48438)
    parser.add_argument("--secure", action="store_true")
    browser = parser.add_mutually_exclusive_group()
    browser.add_argument("--dashboard", action="store_true", help="exercise web management with Chromium")
    browser.add_argument("--open-dashboard", action="store_true", help="open a live Windows Edge operator session")
    browser.add_argument("--benchmark", action="store_true", help="sample status command latency and resources")
    browser.add_argument("--recovery", action="store_true", help="interrupt and restart the temporary robot adapter")
    parser.add_argument("--dashboard-admin", action="store_true", help="log in as temporary demo administrator")
    parser.add_argument("--rviz-stream", action="store_true", help="render RViz in a private virtual screen")
    parser.add_argument("--local-gateway", action="store_true")
    parser.add_argument("--keep-open", action="store_true", help="keep the operator session until its window closes")
    args = parser.parse_args()
    if args.local_gateway and not (args.open_dashboard and args.secure and str(args.rk_host) == "127.0.0.1"):
        parser.error("local simulation requires secure loopback Dashboard")
    if args.keep_open and not args.open_dashboard:
        parser.error("--keep-open requires --open-dashboard")
    if args.rviz_stream and not (args.open_dashboard and args.secure):
        parser.error("--rviz-stream requires --secure --open-dashboard")
    if args.dashboard_admin and not args.open_dashboard:
        parser.error("--dashboard-admin requires --open-dashboard")
    if (args.dashboard or args.open_dashboard) and not args.secure:
        parser.error("dashboard requires --secure")
    args.rk_host = str(args.rk_host)
    subprocess.run([sys.executable, "simulation/models/fetch_go2.py"], cwd=ROOT, check=True)
    log_base = ROOT / "harness/reports/local"
    log_base.mkdir(exist_ok=True)
    logdir = Path(tempfile.mkdtemp(prefix="local-sim-" if args.local_gateway else "hil-three-nodes-", dir=log_base))
    print(f"Raw logs: {logdir}", flush=True)
    try:
        requests = run(args, logdir)
        if requests:
            verify_correlation(logdir, requests)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"HIL failed: {error}", file=sys.stderr, flush=True)
        return 1
    finally:
        report(logdir)
    print("Dashboard session closed" if args.open_dashboard else "PASS real RK3588 HIL", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
