#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
exec .venv/bin/python -m pytest -q tests/unit/test_go2_onboard.py tests/unit/test_go2_adapter.py tests/unit/test_protocol.py tests/integration/test_cloud_transport.py tests/integration/test_robot_adapter.py
