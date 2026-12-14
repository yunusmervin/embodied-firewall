#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
# This preflight does not send any command to the real robot.
harness/acceptance/check_go2_readonly.sh
