#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd -- "$root"
board=${EFW_RK_HOST:-192.168.0.49}
identity=${EFW_RK_IDENTITY:-$HOME/.ssh/embodied_firewall_rk3588}
[[ -f $identity ]] || { printf 'RK3588 identity unavailable\n' >&2; exit 2; }
logdir="$root/harness/reports/local/tst-004"
mkdir -p "$logdir"
.venv/bin/python -m pytest -q tests/integration/test_robot_adapter.py tests/security/test_core.py >"$logdir/local.txt" 2>&1
if ! harness/acceptance/check_hil.sh --secure --recovery --rk-host "$board" --rk-identity "$identity" \
    >"$logdir/rk3588.txt" 2>&1; then
    printf 'Recovery HIL failed; inspect %s/rk3588.txt\n' "$logdir" >&2
    exit 1
fi
rg '^PASS ' "$logdir/rk3588.txt"
printf 'PASS local certificate/session/timeout tests and RK3588 recovery\n'
