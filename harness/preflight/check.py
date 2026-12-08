"""Read-only WSL inventory and optional authenticated RK3588 baseline."""

import argparse
import importlib.util
import platform
import re
import shutil
import ssl
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BOARD_COMMAND = r"""
set -eu
uname -srmo
if [ -r /etc/os-release ]; then cat /etc/os-release; fi
for file in /proc/device-tree/model /proc/device-tree/compatible; do
  if [ -r "$file" ]; then
    printf '%s: ' "$file"
    tr '\000' ' ' < "$file"
    printf '\n'
  fi
done
getconf LONG_BIT
getconf _NPROCESSORS_ONLN
free -h
if command -v ip >/dev/null 2>&1; then ip -brief link | awk '{print $1, $2}'; fi
for name in python3 openssl; do
  if ! command -v "$name" >/dev/null 2>&1; then
    printf '%s: MISSING\n' "$name"
  elif [ "$name" = python3 ]; then
    python3 --version
  else
    openssl version
  fi
done
printf '\nDevice nodes visible to this account\n'
for node in /dev/hwrng /dev/tee[0-9]* /dev/teepriv[0-9]*; do
  if [ -e "$node" ]; then printf '%s\n' "$node"; fi
done
"""


def display_command(argv, *, first_line=False):
    label = " ".join(argv)
    if not shutil.which(argv[0]):
        print(f"{label}: MISSING")
        return
    try:
        result = subprocess.run(argv, capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"{label}: UNKNOWN ({error})")
        return
    raw = result.stdout or result.stderr
    codec = "utf-16-le" if argv[0] == "wsl.exe" and b"\x00" in raw else "utf-8"
    lines = raw.decode(codec, errors="replace").strip().splitlines()
    if first_line:
        lines = lines[:1]
    print(f"{label} (exit {result.returncode})")
    print("\n".join(lines))


def local_inventory():
    print(f"UTC: {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    print(f"Kernel/arch: {platform.release()} / {platform.machine()}")
    print(f"Distribution: {platform.freedesktop_os_release().get('PRETTY_NAME', 'UNKNOWN')}")
    print(f"Python: {platform.python_version()} ({ssl.OPENSSL_VERSION})")
    display_command(["wsl.exe", "--version"])
    display_command(["df", "-h", "."])
    display_command(["free", "-h"])
    for program, flag in (
        ("git", "--version"), ("gcc", "--version"), ("g++", "--version"),
        ("make", "--version"), ("cmake", "--version"), ("ninja", "--version"),
        ("pip3", "--version"), ("uv", "--version"), ("openssl", "version"),
        ("ssh", "-V"), ("nft", "--version"), ("openvpn", "--version"),
    ):
        display_command([program, flag], first_line=True)
    for program in ("ros2", "gz", "ign", "gazebo", "colcon"):
        print(f"{program}: {'FOUND' if shutil.which(program) else 'MISSING'}")
    installed_ros = ", ".join(sorted(path.name for path in Path("/opt/ros").glob("*") if path.is_dir()))
    print(f"ROS under /opt/ros: {installed_ros or 'NONE FOUND'}")
    for module in ("venv", "ensurepip", "pytest", "fastapi", "rclpy"):
        print(f"Python {module}: {'FOUND' if importlib.util.find_spec(module) else 'MISSING'}")
    if shutil.which("ip"):
        print("\nLocal interface states")
        result = subprocess.run(["ip", "-brief", "link"], text=True, capture_output=True, check=False)
        print("\n".join(" ".join(line.split()[:2]) for line in result.stdout.splitlines()))
        result = subprocess.run(["ip", "route", "show", "default"], text=True, capture_output=True, check=False)
        routes = result.stdout.splitlines()
        print(f"IPv4 default route entries: {len(routes) if result.returncode == 0 else 'UNKNOWN'}")


def board_inventory(args):
    argv = [
        "ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
        "-o", "UpdateHostKeys=no", "-o", "ConnectTimeout=5", "-o", "ConnectionAttempts=1",
        "-o", "ClearAllForwardings=yes", "-o", "ForwardAgent=no", "-o", "ForwardX11=no",
        "-o", "PermitLocalCommand=no",
    ]
    local_known_hosts = ROOT / "configs/local/rk3588_known_hosts"
    if local_known_hosts.is_file():
        argv += ["-o", f"UserKnownHostsFile={local_known_hosts}"]
    if args.rk_user:
        argv += ["-l", args.rk_user]
    if args.rk_port:
        argv += ["-p", str(args.rk_port)]
    if args.rk_identity:
        argv += ["-o", "IdentitiesOnly=yes", "-i", str(args.rk_identity.expanduser())]
    print("\nRK3588 authenticated read-only SSH inventory", flush=True)
    try:
        result = subprocess.run(argv + ["--", args.rk_host, BOARD_COMMAND], timeout=20, check=False)
    except subprocess.TimeoutExpired:
        print("RK3588 SSH probe exceeded 20 seconds.")
        return 124
    except OSError as error:
        print(f"RK3588 SSH probe failed to start: {error}")
        return 1
    print(f"RK3588 SSH probe exit: {result.returncode}")
    return result.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rk-host", help="authorized SSH alias, hostname or IP address")
    parser.add_argument("--rk-user", help="SSH username, defaults to OpenSSH configuration")
    parser.add_argument("--rk-port", type=int, help="SSH port, defaults to OpenSSH configuration")
    parser.add_argument("--rk-identity", type=Path, help="path to an existing private key outside the repository")
    args = parser.parse_args()
    if not args.rk_host and any(value is not None for value in (args.rk_user, args.rk_port, args.rk_identity)):
        parser.error("RK3588 user, port and identity require --rk-host")
    if args.rk_host and not re.fullmatch(r"[A-Za-z0-9_:][A-Za-z0-9_.:%-]*", args.rk_host):
        parser.error("invalid RK3588 alias or address")
    if args.rk_user and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", args.rk_user):
        parser.error("invalid RK3588 username")
    if args.rk_port is not None and not 1 <= args.rk_port <= 65535:
        parser.error("SSH port must be in the range 1–65535")
    local_inventory()
    if args.rk_host:
        return board_inventory(args)
    print("\nRK3588 SSH: NOT REQUESTED (provide --rk-host to probe an authorized endpoint)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
