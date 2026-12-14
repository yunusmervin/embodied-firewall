#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
mode=${1:-start}
if [[ $# -gt 1 || $mode != control && $mode != view && $mode != start && $mode != check && $mode != status ]]; then
    printf 'Usage: deployment/go2_demo.sh [start|control|view|check|status]\n' >&2
    exit 2
fi

python="$root/.venv/bin/python"
board=${EFW_RK_HOST:-192.168.0.49}
board_identity=${EFW_RK_IDENTITY:-$HOME/.ssh/embodied_firewall_rk3588}
board_known_hosts=${EFW_RK_KNOWN_HOSTS:-$root/configs/local/rk3588_known_hosts}
jetson=${EFW_JETSON_IP:-192.168.123.18}
jetson_known_hosts=${EFW_JETSON_KNOWN_HOSTS:-$HOME/.ssh/known_hosts}
tools=${EFW_JETSON_TOOLS:-/home/unitree/IIE-PI/Projects-0-UNITREEGO2/components/go2_tools}

active_pid=$(pgrep -f '[p]ython.*-m harness.acceptance.go2_live' | head -n 1 || true)
if [[ $mode == status || -n $active_pid && $mode == start ]]; then
    if [[ -z $active_pid ]]; then
        printf 'No paired Go2 Dashboard is running.\n'
        exit 0
    fi
    printf 'Paired Go2 Dashboard is already running (PID %s).\n' "$active_pid"
    if [[ -x $python ]]; then
        "$python" - "$root/harness/reports/local" "$active_pid" <<'PY'
import json
import pathlib
import sys

log_root = pathlib.Path(sys.argv[1])
pid = int(sys.argv[2])
for path in sorted(log_root.glob("go2-live-*/session.json"), key=lambda p: p.stat().st_mtime, reverse=True):
    try:
        session = json.loads(path.read_text())
    except (OSError, ValueError):
        continue
    if session.get("pid") == pid:
        print("Real Go2: " + session["real_url"])
        if session.get("simulation_url"):
            print("Simulation: " + session["simulation_url"])
        break
PY
    fi
    exit 0
fi

for path in "$python" "$board_identity" "$board_known_hosts" "$jetson_known_hosts"; do
    if [[ ! -r $path ]]; then
        printf 'Required file is missing or unreadable: %s\n' "$path" >&2
        exit 1
    fi
done
for program in ssh ssh-keygen powershell.exe wslpath; do
    command -v "$program" >/dev/null || { printf 'Required command is unavailable: %s\n' "$program" >&2; exit 1; }
done
if [[ ! $jetson =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then
    printf 'EFW_JETSON_IP must be an IPv4 address.\n' >&2
    exit 1
fi

if [[ ${EFW_DEMO_PROXY:-} != 1 ]]; then
    docker image inspect embodied-firewall/simulation:gazebo >/dev/null
    docker image inspect embodied-firewall/rviz-stream:local >/dev/null
fi
"$python" -c 'import playwright.sync_api'

known_key=$(ssh-keygen -F "$jetson" -f "$jetson_known_hosts" | awk '$2 == "ssh-ed25519" {print; exit}')
if [[ -z $known_key ]]; then
    printf 'No pinned Jetson ED25519 host key for %s in %s.\n' "$jetson" "$jetson_known_hosts" >&2
    exit 1
fi
fingerprint=$(ssh-keygen -lf - <<< "$known_key" | awk 'NR == 1 {print $2}')
ssh_board=(ssh -oBatchMode=yes -oConnectTimeout=5 -oStrictHostKeyChecking=yes
           -oUserKnownHostsFile="$board_known_hosts" -i "$board_identity" "root@$board")
"${ssh_board[@]}" true >/dev/null
scanned_key=$(timeout 12 "${ssh_board[@]}" "ssh-keyscan -T 4 -t ed25519 $jetson" 2>/dev/null)
observed=$(ssh-keygen -lf - <<< "$scanned_key" | awk 'NR == 1 {print $2}')
if [[ $observed != "$fingerprint" ]]; then
    printf 'Jetson SSH fingerprint does not match the pinned key.\n' >&2
    exit 1
fi
printf 'Preflight passed: local tools, RK3588 SSH, Jetson host key.\n'
if [[ $mode == check ]]; then
    exit 0
fi

printf 'Starting administrator Dashboard with real Go2. Jetson password is prompted securely.\n'
options=()
if [[ $mode == control ]]; then
    options=(--posture --motion)
elif [[ $mode == start ]]; then
    options=(--posture --motion --local-app-uid 65534)
fi
if [[ ${EFW_DEMO_PROXY:-} == 1 ]]; then
    options+=(--board-ethernet "$board" --no-with-simulation --sdk-interface "${EFW_MONITOR_INTERFACE:?}")
fi
exec "$python" -m harness.acceptance.go2_live "${options[@]}" \
    --board "$board" --board-identity "$board_identity" \
    --board-known-hosts "$board_known_hosts" --jetson "$jetson" \
    --jetson-fingerprint "$fingerprint" --tools "$tools"
