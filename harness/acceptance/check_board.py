"""Run transient ARM64 runtime and bidirectional TCP checks over authorized SSH."""

import argparse
import ipaddress
import select
import socket
import subprocess
import sys
from pathlib import Path

from harness.preflight.check import ssh_arguments

TIMEOUT = 8
PAYLOAD = b"efw-tcp-check\n"
REMOTE_PYTHON = "PYTHONDONTWRITEBYTECODE=1 python3 -u -"

RUNTIME = """\
import asyncio
import platform
import sqlite3
import ssl

EXPECTED = b"efw-runtime-ok"

async def reply(reader, writer):
    try:
        message = await asyncio.wait_for(reader.readexactly(len(EXPECTED)), 3)
        with sqlite3.connect(":memory:") as db:
            db.execute("create table events (payload blob)")
            db.execute("insert into events values (?)", (message,))
            (stored,) = db.execute("select payload from events").fetchone()
        writer.write(stored)
        await writer.drain()
    finally:
        writer.close()
        await writer.wait_closed()

async def main():
    assert platform.machine() == "aarch64", platform.machine()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    assert ssl.HAS_TLSv1_3
    server = await asyncio.start_server(reply, "127.0.0.1", 0)
    async with server:
        host, port = server.sockets[0].getsockname()
        reader, writer = await asyncio.open_connection(host, port)
        try:
            writer.write(EXPECTED)
            await writer.drain()
            received = await asyncio.wait_for(reader.readexactly(len(EXPECTED)), 3)
            if received != EXPECTED:
                raise RuntimeError("gateway runtime response mismatch")
        finally:
            writer.close()
            await writer.wait_closed()
        print(f"PASS ARM64 asyncio TCP echo via SQLite memory store ({host}:{port})")
    print(f"PASS TLS 1.3 context available ({ssl.OPENSSL_VERSION})")

asyncio.run(asyncio.wait_for(main(), 6))
"""

NETWORK = """\
import os
import socket

PAYLOAD = b"efw-tcp-check\\n"
wsl, _, board, _ = os.environ["SSH_CONNECTION"].split()
with socket.socket() as server:
    server.settimeout(8)
    server.bind((board, 0))
    server.listen(1)
    print(f"READY {board} {server.getsockname()[1]} {wsl}")
    incoming, peer = server.accept()
    with incoming:
        incoming.settimeout(8)
        with incoming.makefile("rb") as stream:
            if peer[0] != wsl or stream.readline(len(PAYLOAD)) != PAYLOAD:
                raise RuntimeError("unexpected WSL peer or test frame")
            incoming.sendall(PAYLOAD)

with socket.create_connection((wsl, PORT), timeout=8, source_address=(board, 0)) as outgoing:
    outgoing.sendall(PAYLOAD)
    with outgoing.makefile("rb") as stream:
        if stream.readline(len(PAYLOAD)) != PAYLOAD:
            raise RuntimeError("unexpected WSL test response")
    print(f"PASS RK3588 -> WSL {board} -> {wsl}:{PORT}")
"""


def network_check(ssh, board, wsl_port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
        route.connect((board, 22))
        wsl = route.getsockname()[0]

    with socket.socket() as listener:
        listener.settimeout(TIMEOUT)
        listener.bind((wsl, wsl_port))
        listener.listen(1)
        port = listener.getsockname()[1]
        command = [*ssh, REMOTE_PYTHON]
        with subprocess.Popen(command, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
            try:
                process.stdin.write(f"PORT = {port}\n{NETWORK}")
                process.stdin.close()
                if not select.select([process.stdout], [], [], TIMEOUT)[0]:
                    raise TimeoutError("no board listener announcement")
                parts = process.stdout.readline().split()
                if len(parts) != 4 or parts[0] != "READY" or parts[1] != board or parts[3] != wsl:
                    raise RuntimeError("SSH endpoint addresses differ from the direct TCP route")
                board_port = int(parts[2])
                print(f"Listeners: RK3588 {board}:{board_port}; WSL {wsl}:{port}", flush=True)
                with socket.create_connection((board, board_port), timeout=TIMEOUT, source_address=(wsl, 0)) as client:
                    client.sendall(PAYLOAD)
                    with client.makefile("rb") as stream:
                        if stream.readline(len(PAYLOAD)) != PAYLOAD:
                            raise RuntimeError("unexpected RK3588 test response")
                print(f"PASS WSL -> RK3588 {wsl} -> {board}:{board_port}", flush=True)
                try:
                    incoming, peer = listener.accept()
                except TimeoutError as error:
                    raise TimeoutError(f"RK3588 -> WSL timed out on {wsl}:{port}") from error
                with incoming:
                    incoming.settimeout(TIMEOUT)
                    with incoming.makefile("rb") as stream:
                        if peer[0] != board or stream.readline(len(PAYLOAD)) != PAYLOAD:
                            raise RuntimeError("unexpected RK3588 peer or test frame")
                        incoming.sendall(PAYLOAD)
                result = process.wait(timeout=TIMEOUT)
                print(process.stdout.read(), end="")
                return result
            finally:
                if process.poll() is None:
                    process.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("runtime", "network"))
    parser.add_argument("--rk-host", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--rk-user", default="root")
    parser.add_argument("--rk-port", type=int, default=22)
    parser.add_argument("--rk-identity", type=Path, required=True)
    parser.add_argument("--wsl-port", type=int, default=0, help="optional fixed port for the WSL listener")
    args = parser.parse_args()
    args.rk_host = str(args.rk_host)
    if not 1 <= args.rk_port <= 65535:
        parser.error("invalid SSH port")
    if not 0 <= args.wsl_port <= 65535:
        parser.error("invalid WSL port")
    if args.check == "runtime" and args.wsl_port:
        parser.error("--wsl-port is only used by the network check")
    ssh = ssh_arguments(args)
    try:
        if args.check == "runtime":
            return subprocess.run([*ssh, REMOTE_PYTHON], input=RUNTIME, text=True, timeout=20).returncode
        return network_check(ssh, args.rk_host, args.wsl_port)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        print(f"{args.check} check failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
