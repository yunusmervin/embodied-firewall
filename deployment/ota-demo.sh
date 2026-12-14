#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname -- "$0")/.."
umask 077
mkdir -p .run
exec 9>.run/ota-demo.lock
flock -n 9 || { echo "OTA panel already running"; exit 1; }
if [[ ${1:-} == --with-controller ]]; then
    [[ $# == 1 && ${EFW_DEMO_TRUSTED:-} == 1 ]] || { echo "Trusted site confirmation required"; exit 2; }
    export EFW_JETSON_IP=${EFW_DEMO_JETSON_IP:?Set verified Jetson WiFi IPv4}
    export EFW_DEMO_PROXY=1
    : "${EFW_MONITOR_INTERFACE:?Set verified Go2 SDK interface}"
    : "${EFW_JETSON_TOOLS:?Set verified GO2TOOLS root}"
    : "${EFW_RK_HOST:?Set verified RK3588 WiFi IPv4}"
    .venv/bin/python -c 'import sys; from deployment.demo_nodes import private_ip; sys.exit(int(private_ip(sys.argv[1]) == private_ip(sys.argv[2])))' "$EFW_RK_HOST" "$EFW_JETSON_IP"
    export EFW_MONITOR_STATUS_TOOL="$EFW_JETSON_TOOLS/go2-robot-state/build/robot_state"
    exec deployment/go2_demo.sh view
fi
exec .venv/bin/python -m deployment.ota_demo "$@"
