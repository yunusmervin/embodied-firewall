"""Run a temporary, read-only Go2 Dashboard with existing SSH identities."""

import argparse
import getpass
import io
import json
import os
import secrets
import select
import shlex
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from concurrent.futures import Future, ThreadPoolExecutor
from threading import Event, Thread
from contextlib import ExitStack, contextmanager
from pathlib import Path
from urllib.request import Request

from protocols.go2_onboard import MOTION_ACTIONS, MOTION_CHECKS
from harness.acceptance.dashboard_live import open_dashboard
from harness.acceptance.hil import (
    BOOTSTRAP, LOOPBACK_HTTP, ROOT, api_url, close_gateway, process,
    provision, stop, wait_until, wsl_ip,
)

LINK = ("protocols/go2_onboard.py", "robot/go2_transport.py")
JETSON = (*LINK, "robot/go2_adapter.py", "robot/go2_execution.py", "robot/go2_service.py")
GATEWAY = (
    *LINK, "robot/go2_adapter.py", "protocols/efw.py", "gateway/transport/service.py", "gateway/audit/events.py",
    "gateway/crypto/transport.py", "gateway/identity/registry.py", "gateway/policy/rules.py",
)


def launch(stack, log, ssh, module, args, files, extras, env=None):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as package:
        for filename in files:
            package.write(ROOT / filename, filename)
        for name, content in extras.items():
            package.writestr(name, content)
    data = archive.getvalue()
    remote = BOOTSTRAP.replace("gateway.transport.service", module).replace(
        '("key.pem", "identities.db")', '("key.pem", "identities.db", "gateway.signers", "jetson.signers")',
    )
    command = "PYTHONDONTWRITEBYTECODE=1 " + shlex.join(["python3", "-u", "-c", remote, "0", *args])
    with log.open("wb") as output:
        child = subprocess.Popen([*ssh, command], stdin=subprocess.PIPE, stdout=output,
                                 stderr=subprocess.STDOUT, env=env)
    stack.callback(close_gateway, child)
    child.stdin.write(len(data).to_bytes(4, "big") + data)
    child.stdin.flush()


def session_signer(stack, ssh, env=None):
    """Generate on the signing node. Only its public key crosses SSH."""
    script = """
import json, pathlib, subprocess, sys, tempfile
with tempfile.TemporaryDirectory(prefix='efw-signer-') as directory:
    path = pathlib.Path(directory) / 'identity'
    subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(path)], check=True)
    print(json.dumps([str(path), path.with_suffix('.pub').read_text().split()[:2]]), flush=True)
    sys.stdin.buffer.read(1)
"""
    proc = subprocess.Popen([*ssh, shlex.join(["python3", "-u", "-c", script])],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)
    stack.callback(close_gateway, proc)
    if not select.select([proc.stdout], [], [], 12)[0]:
        raise RuntimeError("remote signing identity setup timed out")
    path, public = json.loads(proc.stdout.readline())
    if public[0] != "ssh-ed25519":
        raise RuntimeError("expected remote Ed25519 key")
    return path, " ".join(public)


def remote_clock_offset_ms(ssh, env=None):
    """Estimate remote-minus-local epoch offset at the measured RTT midpoint."""
    command = shlex.join(["python3", "-c", "import time; print(time.time_ns() // 1000000)"])
    started = time.time_ns()
    output = subprocess.check_output([*ssh, command], env=env, timeout=12, text=True)
    ended = time.time_ns()
    rtt_ms = (ended - started) / 1_000_000
    if rtt_ms > 2000:
        raise RuntimeError("clock calibration RTT exceeds 2 seconds")
    return round(int(output.strip()) - (started + ended) / 2_000_000), round(rtt_ms)


def write_clock_offset(ssh, env, path, offset_ms):
    script = "import pathlib,sys; pathlib.Path(sys.argv[1]).write_text(sys.argv[2])"
    subprocess.check_call([*ssh, shlex.join(["python3", "-c", script, path, str(offset_ms)])],
                          env=env, stdout=subprocess.DEVNULL)


def maintain_clock_calibration(stack, board_ssh, jetson_ssh, env, path, initial_offset, log):
    stopped = Event()
    current = initial_offset
    last_error = None

    def serve():
        nonlocal current, last_error
        while not stopped.is_set():
            try:
                board_clock, _ = remote_clock_offset_ms(board_ssh)
                jetson_clock, _ = remote_clock_offset_ms(jetson_ssh, env)
                offset = jetson_clock - board_clock
                if abs(offset) > 300000:
                    raise RuntimeError("clock offset exceeds 5 minutes")
                write_clock_offset(jetson_ssh, env, path, offset)
                if offset != current:
                    with log.open("a") as output:
                        output.write(json.dumps({"jetson_minus_gateway_clock_ms": offset}) + "\n")
                    current = offset
                last_error = None
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
                if str(error) != last_error:
                    with log.open("a") as output:
                        output.write(json.dumps({"clock_calibration_error": str(error)[:160]}) + "\n")
                    last_error = str(error)
            stopped.wait(5)

    thread = Thread(target=serve, daemon=True)

    def close():
        stopped.set()
        thread.join(timeout=8)

    stack.callback(close)
    thread.start()


def listening(port):
    try:
        with socket.create_connection(("127.0.0.1", port), .2):
            return True
    except OSError:
        return False


def keep_alive(stack, command, log, *, env=None):
    stopped = Event()
    children = []

    def serve():
        with log.open("ab") as output:
            while not stopped.is_set():
                child = subprocess.Popen(command, cwd=ROOT, stdin=subprocess.DEVNULL,
                                         stdout=output, stderr=subprocess.STDOUT, env=env)
                children.append(child)
                while child.poll() is None and not stopped.wait(.5):
                    pass
                if stopped.is_set():
                    stop(child)
                    break
                output.write(f"process exited status={child.returncode}; restarting in 1s\n".encode())
                output.flush()
                stopped.wait(1)

    thread = Thread(target=serve, daemon=True)

    def close():
        stopped.set()
        if children:
            stop(children[-1])
        thread.join(timeout=8)

    stack.callback(close)
    thread.start()


@contextmanager
def simulation_dashboard(args, logdir):
    from harness.acceptance.hil import run as run_simulation

    subprocess.run([sys.executable, "simulation/models/fetch_go2.py"], cwd=ROOT, check=True)
    simulation_logs = logdir / "simulation"
    simulation_logs.mkdir()
    options = argparse.Namespace(rk_host=args.board, rk_identity=args.board_identity,
        rk_user="root", rk_port=22, secure=True, open_dashboard=True, dashboard=False,
        dashboard_admin=True, rviz_stream=True, keep_open=True, cloud_port=args.simulation_port)
    ready = Future()
    closed = Event()

    def serve(url, token, **kwargs):
        ready.set_result((url, token))
        closed.wait()

    def run():
        try:
            run_simulation(options, simulation_logs, dashboard_viewer=serve)
        except Exception as error:
            if not ready.done():
                ready.set_exception(error)
            raise

    with ThreadPoolExecutor(max_workers=1) as executor:
        worker = executor.submit(run)
        try:
            yield ready.result(timeout=120)
        finally:
            closed.set()
            worker.result()


def run(args, work, logdir):
    board = args.board
    jetson = args.jetson
    rk = ["ssh", "-oBatchMode=yes", "-oConnectTimeout=5", "-oStrictHostKeyChecking=yes",
          "-oUserKnownHostsFile=" + str(args.board_known_hosts), "-i", str(args.board_identity)]
    end = "root@" + board
    keyscan = subprocess.check_output([*rk, end, shlex.join([
        "ssh-keyscan", "-T", "4", "-t", "ed25519", jetson,
    ])], stderr=subprocess.DEVNULL)
    fingerprint = subprocess.check_output(["ssh-keygen", "-lf", "-"], input=keyscan).decode().split()[1]
    if fingerprint != args.jetson_fingerprint:
        raise RuntimeError("Jetson SSH fingerprint mismatch")
    known = work / "jetson-known-hosts"
    known.write_bytes(keyscan)
    ask = work / "askpass"
    ask.write_text('#!/bin/sh\nprintf "%s\\n" "$EFW_JETSON_PASSWORD"\n')
    ask.chmod(0o700)
    password = os.environ.pop("EFW_JETSON_PASSWORD", None)
    if password is None:
        password = getpass.getpass("Jetson SSH password (Enter to cancel): ")
        if not password:
            raise SystemExit("Jetson login cancelled.")
    env = {**os.environ, "SSH_ASKPASS": str(ask), "SSH_ASKPASS_REQUIRE": "force",
           "EFW_JETSON_PASSWORD": password}
    js = ["ssh", "-oConnectTimeout=8", "-oStrictHostKeyChecking=yes", "-oHostKeyAlgorithms=ssh-ed25519",
          "-oNumberOfPasswordPrompts=1", "-oUserKnownHostsFile=" + str(known),
          "-oProxyCommand=" + shlex.join([*rk, "-W", jetson + ":22", end])]
    target = "unitree@" + jetson
    provision(work)
    admin = secrets.token_urlsafe(36)
    (work / "admin").write_text(admin)
    (work / "admin").chmod(0o600)
    policy = json.loads((ROOT / "configs/policy.example.json").read_text())
    policy["rules"][0].update(target="go2-real", commands=["status", *MOTION_CHECKS] + (["stand", "crouch"] if args.posture else []))
    if args.motion:
        policy["rules"][0]["commands"] += [*MOTION_ACTIONS, "stop", "resume_motion"]
    if args.local_app_uid is not None:
        policy["rules"].append(dict(policy["rules"][0], role="local", subject="uid-" + str(args.local_app_uid), commands=["status"]))
    (work / "policy.json").write_text(json.dumps(policy))
    with ExitStack() as cleanup:
        board_key, board_pub = session_signer(cleanup, [*rk, end])
        jetson_key, jetson_pub = session_signer(cleanup, [*js, target], env)
        board_clock, board_rtt = remote_clock_offset_ms([*rk, end])
        jetson_clock, jetson_rtt = remote_clock_offset_ms([*js, target], env)
        clock_offset = jetson_clock - board_clock
        if abs(clock_offset) > 300000:
            raise RuntimeError("Jetson/RK3588 clock offset exceeds 5 minutes; synchronize device clocks")
        (logdir / "startup.log").write_text(json.dumps({
            "jetson_minus_gateway_clock_ms": clock_offset,
            "clock_calibration_rtt_ms": {"rk3588": board_rtt, "jetson": jetson_rtt},
        }) + "\n")
        clock_file = str(Path(jetson_key).with_name("gateway-clock-offset"))
        write_clock_offset([*js, target], env, clock_file, clock_offset)
        launch(cleanup, logdir / "jetson.log", [*js, target], "robot.go2_service", [
            "--bind", jetson, "--gateway", args.board_ethernet, "--tools", args.tools,
            "--interface", args.sdk_interface, "--key", jetson_key, "--gateway-signers", "./tls/gateway.signers", "--ledger", "./ledger.db",
            "--gateway-clock-offset-ms", str(clock_offset), "--gateway-clock-offset-file", clock_file,
            *(["--posture"] if args.posture else []),
            *(["--motion"] if args.motion else []),
        ], JETSON, {"tls/gateway.signers": ("gateway " + board_pub + "\n").encode()}, env)
        maintain_clock_calibration(cleanup, [*rk, end], [*js, target], env, clock_file, clock_offset, logdir / "clock.log")
        with socket.socket() as candidate:
            candidate.bind(("127.0.0.1", 0))
            camera_port = candidate.getsockname()[1]
        keep_alive(cleanup, [*js, "-N", "-oExitOnForwardFailure=yes", "-L",
            f"127.0.0.1:{camera_port}:127.0.0.1:8001", target], logdir / "camera-tunnel.log", env=env)
        wait_until(lambda: listening(camera_port), label="Go2 front camera forward")
        frame = work / "go2.jpg"
        keep_alive(cleanup, [sys.executable, "-m", "robot.go2_camera",
            "--url", f"http://127.0.0.1:{camera_port}/stream.mjpg", "--output", str(frame)], logdir / "camera.log")
        bind = wsl_ip(board)
        cloud = process([sys.executable, "-m", "cloud.backend.hil", "--tls-dir", str(work / "cloud"),
            "--gateway-bind", bind, "--gateway-ip", board, "--gateway-port", str(args.cloud_port),
            "--api-port", "0", "--robot-id", "go2-real", "--api-token-file", str(work / "operator.token"),
            "--admin-token-file", str(work / "admin"), "--management-db", str(work / "m.db"),
            "--baseline-policy", str(work / "policy.json"), "--go2-camera-frame", str(frame),
            *(["--go2-posture"] if args.posture else []),
            *(["--go2-motion"] if args.motion else [])], logdir / "cloud.log")
        cleanup.callback(stop, cloud)
        url = wait_until(lambda: api_url(logdir / "cloud.log"), label="Go2 Dashboard API")
        extras = {"tls/" + name: (work / "gateway" / name).read_bytes()
                  for name in ("cert.pem", "key.pem", "ca.pem", "identities.db")}
        extras.update({"tls/jetson.signers": ("jetson " + jetson_pub + "\n").encode(), "policy.json": (work / "policy.json").read_bytes()})
        launch(cleanup, logdir / "rk3588.log", [*rk, end], "gateway.transport.service", [
            "--tls-dir", "./tls", "--policy", "./policy.json", "--listen-ip", args.board_ethernet,
            "--robot-ip", jetson, "--robot-id", "go2-real", "--onboard-key", board_key, "--jetson-signers", "./tls/jetson.signers",
            *(["--local-app-uid", str(args.local_app_uid)] if args.local_app_uid is not None else []),
            "--cloud-ip", bind, "--cloud-port", str(args.cloud_port),
            *(["--onboard-posture"] if args.posture else []),
            *(["--onboard-motion"] if args.motion else []),
        ], GATEWAY, extras)

        def request(path, body=None):
            req = Request(url + path, data=body, headers={
                "Authorization": "Bearer " + admin, "Content-Type": "application/json",
            })
            with LOOPBACK_HTTP.open(req, timeout=7) as response:
                return json.load(response)

        last_diagnostic = None

        def online():
            nonlocal last_diagnostic
            status = request("/api/dashboard")
            diagnostic = {name: status.get(name) for name in
                          ("controller", "onboard_diagnostic", "onboard_link")}
            if diagnostic != last_diagnostic:
                with (logdir / "startup.log").open("a") as output:
                    output.write(json.dumps(diagnostic) + "\n")
                last_diagnostic = diagnostic
            return status["controller"] == "online" and status["gateway"]["tls"] == "TLSv1.3"

        wait_until(online, timeout=60, label="true Go2 status")
        result = request("/devices/go2-real/commands", b'{"action":"status"}')
        if not result["ok"] or result["state"].get("source") != "go2-odometry":
            raise RuntimeError("real Go2 status request failed")
        print("Go2 read-only status confirmed: " + result["request_id"], flush=True)
        peer = cleanup.enter_context(simulation_dashboard(args, logdir)) if args.with_simulation else None
        (logdir / "session.json").write_text(json.dumps({
            "pid": os.getpid(), "real_url": url,
            "simulation_url": peer[0] if peer else None,
        }) + "\n")
        open_dashboard(url, admin, duration=None, administrator=True, onboard=True, motion=args.motion, simulation=peer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", required=True)
    parser.add_argument("--board-identity", type=Path, required=True)
    parser.add_argument("--board-known-hosts", type=Path, required=True)
    parser.add_argument("--sdk-interface", default="eth0")
    parser.add_argument("--board-ethernet", default="192.168.123.99")
    parser.add_argument("--jetson", default="192.168.123.18")
    parser.add_argument("--jetson-fingerprint", required=True)
    parser.add_argument("--tools", required=True)
    parser.add_argument("--cloud-port", type=int, default=48438)
    parser.add_argument("--with-simulation", action=argparse.BooleanOptionalAction, default=True,
                        help="pair the Go2 camera with a live RViz Dashboard")
    parser.add_argument("--simulation-port", type=int, default=48439)
    parser.add_argument("--local-app-uid", type=int, help="optional ordinary RK3588 caller, initially status only")
    parser.add_argument("--posture", action="store_true", help="enable supervised stand and crouch")
    parser.add_argument("--motion", action="store_true", help="enable supervised fixed moves")
    args = parser.parse_args()
    if args.with_simulation and args.cloud_port == args.simulation_port:
        parser.error("simulation and onboard gateway ports must differ")
    if args.motion and not args.posture:
        parser.error("--motion requires --posture")
    log_base = ROOT / "harness/reports/local"
    log_base.mkdir(parents=True, exist_ok=True)
    logdir = Path(tempfile.mkdtemp(prefix="go2-live-", dir=log_base))
    print("Local logs: " + str(logdir), flush=True)
    with tempfile.TemporaryDirectory(prefix="efw-go2-live-") as directory:
        run(args, Path(directory), logdir)


if __name__ == "__main__":
    main()
