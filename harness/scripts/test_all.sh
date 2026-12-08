#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
if [[ ${1:-} == --help ]]; then
    printf 'Usage: test_all.sh\nRun P5 local, simulation, and authorized RK3588 regression.\nSet EFW_RK_HOST and EFW_RK_IDENTITY to override the current lab target.\n'
    exit 0
fi
if (( $# )); then
    printf 'Unexpected arguments. See test_all.sh --help.\n' >&2
    exit 2
fi
cd -- "$root"
export PYTHONPATH="$root"
logdir="$root/harness/reports/local/tst-001"
mkdir -p "$logdir"
run_case() {
    local label=$1
    shift
    printf 'RUN %s\n' "$label"
    if "$@" >"$logdir/$label.txt" 2>&1; then
        printf 'PASS %s\n' "$label"
    else
        local status=$?
        printf 'FAIL %s (exit %s; log %s)\n' "$label" "$status" "$logdir/$label.txt" >&2
        return "$status"
    fi
}
run_case g0 python3 harness/acceptance/g0.py
run_case python .venv/bin/python -m pytest -q tests/unit tests/integration tests/security
run_case go2 harness/acceptance/check_simulation.sh go2
board=${EFW_RK_HOST:-192.168.0.49}
identity=${EFW_RK_IDENTITY:-$HOME/.ssh/embodied_firewall_rk3588}
if [[ ! -f $identity ]]; then
    printf 'SKIP rk3588-hil and browser: identity file unavailable (%s)\n' "$identity"
    exit 0
fi
run_case rk3588-hil harness/acceptance/check_hil.sh --secure --rk-host "$board" --rk-identity "$identity"
run_case browser harness/acceptance/check_management_e2e.sh --rk-host "$board" --rk-identity "$identity"
printf 'PASS TST-001 regression; logs in %s\n' "$logdir"
