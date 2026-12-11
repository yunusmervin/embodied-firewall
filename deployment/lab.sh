#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd "$root"
mode=${1:-}
case "$mode" in
    verify) options=() ;;
    dashboard) options=(--open-dashboard) ;;
    screen)
        docker image inspect embodied-firewall/rviz-stream:local >/dev/null ||
            { printf 'Build the RViz stream image using docs/deployment/p5-lab.md.\n' >&2; exit 2; }
        options=(--open-dashboard --dashboard-admin --rviz-stream --keep-open)
        ;;
    *) printf 'Usage: deployment/lab.sh {verify|dashboard|screen}\n' >&2; exit 2 ;;
esac
[[ $# == 1 && -n ${EFW_RK_HOST:-} && -r ${EFW_RK_IDENTITY:-/nonexistent} ]] ||
    { printf 'Set EFW_RK_HOST and EFW_RK_IDENTITY for an authorized board.\n' >&2; exit 2; }
docker image inspect embodied-firewall/simulation:gazebo >/dev/null
exec harness/acceptance/check_hil.sh --secure "${options[@]}" \
    --rk-host "$EFW_RK_HOST" --rk-identity "$EFW_RK_IDENTITY" \
    --rk-user "${EFW_RK_USER:-root}" --rk-port "${EFW_RK_PORT:-22}"
