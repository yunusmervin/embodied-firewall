#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
.venv/bin/python -m harness.acceptance.go2_live --help >/dev/null
harness/acceptance/check_go2_onboard.sh
harness/acceptance/check_go2_dashboard.sh
