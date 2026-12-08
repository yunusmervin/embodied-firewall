"""Collect RK3588 hardware crypto evidence without writing files on the board."""

import argparse
import ipaddress
import subprocess
from pathlib import Path

from harness.preflight.check import ssh_arguments

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rk-host", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--rk-identity", type=Path, required=True)
    parser.add_argument("--rk-user", default="root")
    parser.add_argument("--rk-port", type=int, default=22)
    args = parser.parse_args()
    args.rk_host = str(args.rk_host)
    result = subprocess.run(
        [*ssh_arguments(args), "PYTHONDONTWRITEBYTECODE=1 python3 -u -"],
        input=(ROOT / "gateway/hardware/probe.py").read_bytes(), timeout=20, check=False,
    )
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
