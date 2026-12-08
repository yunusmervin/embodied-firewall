#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
exec unshare -Urn -- python3 "$root/harness/acceptance/network_isolation.py" "$root/configs/isolation-lab.nft"
