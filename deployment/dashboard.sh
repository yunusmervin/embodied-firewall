#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
export EFW_RK_HOST=${EFW_RK_HOST:-192.168.0.49}
export EFW_RK_IDENTITY=${EFW_RK_IDENTITY:-$HOME/.ssh/embodied_firewall_rk3588}
mkdir -p .run
exec 9>.run/dashboard.lock
# Serialize cold starts. The running HIL process keeps this lock.
if ! flock -n 9; then
    echo "Waiting for the existing Dashboard..."
    exec .venv/bin/python -m deployment.focus_dashboard
fi
if pgrep -u "$UID" -f '^[^ ]*python[0-9.]* -m harness\.acceptance\.(hil .*--open-dashboard|go2_live )' >/dev/null; then
    exec .venv/bin/python -m deployment.focus_dashboard
fi
echo "Checking Docker, RK3588 and simulation services..."
timeout 15 docker info >/dev/null
echo "Keep this console open. Close the Dashboard tab to stop."
mode=${1:-control}
if [[ $mode != view && $mode != control ]]; then
    echo "Usage: deployment/dashboard.sh [view|control]" >&2
    exit 2
fi
if deployment/go2_demo.sh "$mode"; then
    exit 0
else
    rc=$?
    if (( rc >= 128 )); then exit "$rc"; fi
fi
unset EFW_JETSON_PASSWORD EFW_DEMO_PROXY
export EFW_OFFLINE_ONBOARD_TAB=1
echo "Go2 unavailable. Starting simulation with RK3588..."
if deployment/lab.sh screen; then
    exit 0
else
    rc=$?
    if (( rc >= 128 )); then exit "$rc"; fi
fi
echo "RK3588 simulation unavailable. Starting local simulation..."
exec harness/acceptance/check_hil.sh --secure --local-gateway --open-dashboard \
    --dashboard-admin --rviz-stream --keep-open --rk-host 127.0.0.1 --rk-identity "$EFW_RK_IDENTITY"
