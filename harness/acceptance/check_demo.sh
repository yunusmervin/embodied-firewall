#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
exec harness/acceptance/check_management_e2e.sh \
  --rk-host "${EFW_RK_HOST:-192.168.0.49}" \
  --rk-identity "${EFW_RK_IDENTITY:-$HOME/.ssh/embodied_firewall_rk3588}" \
  --rk-user "${EFW_RK_USER:-root}" --rk-port "${EFW_RK_PORT:-22}"
