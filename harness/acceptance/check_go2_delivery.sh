#!/usr/bin/env bash
# Offline checks for the P6 delivery. Field evidence and user acceptance are reviewed separately.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
for file in simulation/models/fetch_go2.py simulation/models/go2_world.py simulation/worlds/quadruped.sdf \
  simulation/gui/go2.rviz simulation/gui/start.sh deployment/lab.sh docs/deployment/p5-lab.md \
  docs/deployment/p6-go2.md harness/reports/TST-006-demo.md harness/reports/ROB-007-preflight.md \
  harness/reports/G6-acceptance.md; do
  test -s "$file" || { echo "Missing delivery input: $file" >&2; exit 1; }
done
bash -n deployment/lab.sh
harness/acceptance/check_go2_deploy.sh
harness/acceptance/check_go2_hardware.sh
echo "Offline delivery checks passed. See G6-acceptance.md for field acceptance status."
