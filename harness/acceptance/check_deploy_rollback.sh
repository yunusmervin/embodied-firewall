#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export EFW_RK_HOST=${EFW_RK_HOST:-192.168.0.49}
export EFW_RK_IDENTITY=${EFW_RK_IDENTITY:-$HOME/.ssh/embodied_firewall_rk3588}
containers() { docker ps -a --filter name=efw-hil- --format '{{.ID}}' | sort; }
before=$(containers)
for round in 1 2; do
    deployment/lab.sh verify
    [[ $(containers) == "$before" ]]
    printf 'PASS temporary deployment and container cleanup round %s\n' "$round"
done
