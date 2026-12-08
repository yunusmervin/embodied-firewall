#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
if [[ ${1:-} == --help ]]; then
    printf 'Usage: test_all.sh\nRun G0 acceptance and G0 regression tests. Exit 0 on success, 1 on test failure, 2 for bad arguments.\n'
    exit 0
fi
if (( $# )); then
    printf 'Unexpected arguments. See test_all.sh --help.\n' >&2
    exit 2
fi
cd -- "$root"
export PYTHONPATH="$root"
python3 harness/acceptance/g0.py
python3 -m unittest discover -s tests/unit -v
