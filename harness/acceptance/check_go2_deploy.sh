#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
python=.venv/bin/python
"$python" -m gateway.transport.service --help >/dev/null
"$python" -m robot.go2_service --help >/dev/null
"$python" -m robot.go2_camera --help >/dev/null
"$python" -m cloud.backend.hil --help >/dev/null
harness/acceptance/check_go2_onboard.sh
