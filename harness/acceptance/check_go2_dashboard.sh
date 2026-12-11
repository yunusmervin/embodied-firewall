#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
exec .venv/bin/python -m pytest -q tests/integration/test_management.py tests/unit/test_go2_camera.py
