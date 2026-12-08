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
printf '\nCPU identification\n'
awk '/^CPU (implementer|architecture|part)[[:space:]]*:/ && !seen[$0]++' /proc/cpuinfo
printf '\nC library and root filesystem\n'
getconf GNU_LIBC_VERSION 2>/dev/null || :
awk '$2 == "/" {print $3, $4}' /proc/mounts
printf '\nTool availability\n'
for name in apt-get opkg gcc make pip3; do
  if command -v "$name" >/dev/null 2>&1; then
    printf '%s: FOUND\n' "$name"
  else
    printf '%s: MISSING\n' "$name"
  fi
done
for name in python3 openssl; do
  if ! command -v "$name" >/dev/null 2>&1; then
    printf '%s: MISSING\n' "$name"
  elif [ "$name" = python3 ]; then
    python3 --version
  else
    openssl version
  fi
done
if command -v python3 >/dev/null 2>&1; then
  PYTHONDONTWRITEBYTECODE=1 python3 - <<'PYTHON'
import importlib

for name in ("ssl", "asyncio", "sqlite3", "venv", "ensurepip"):
    try:
        module = importlib.import_module(name)
    except (ImportError, OSError) as error:
        print(f"Python {name}: unavailable ({error})")
    else:
        print(f"Python {name}: import OK")
        if name == "ssl":
            print(f"Python SSL backend: {module.OPENSSL_VERSION}")
            print(f"Python TLS 1.3 support: {module.HAS_TLSv1_3}")
PYTHON
fi
printf '\nDevice nodes visible to this account\n'
for node in /dev/hwrng /dev/tee[0-9]* /dev/teepriv[0-9]*; do
  if [ -e "$node" ]; then printf '%s\n' "$node"; fi
done
printf '\nKernel platform driver names matching crypto, RNG or TEE\n'
for driver in /sys/bus/platform/drivers/*; do
  case "${driver##*/}" in
    *crypto*|*rng*|*optee*|*tee*) printf '%s\n' "${driver##*/}" ;;
  esac
done
printf '\nCrypto API driver names matching Rockchip\n'
if [ -r /proc/crypto ]; then
  awk '$1 == "driver" && tolower($3) ~ /rk3588|rk-crypto|rockchip/ {print $3}' /proc/crypto
fi
printf '\nHardware RNG providers\n'
for setting in rng_current rng_available; do
  path="/sys/class/misc/hw_random/$setting"
  if [ -r "$path" ]; then
    printf '%s: ' "$setting"
    cat "$path"
  fi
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


def ssh_arguments(args):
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
    return argv + ["--", args.rk_host]


def board_inventory(args):
    print("\nRK3588 authenticated read-only SSH inventory", flush=True)
    try:
        result = subprocess.run(ssh_arguments(args) + [BOARD_COMMAND], timeout=20, check=False)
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
