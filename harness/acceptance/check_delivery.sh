#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p .run
tmp=$(mktemp -d)
trap 'rm -r -- "$tmp"' EXIT
git ls-files -z -c -o --exclude-standard |
  sort -zu |
  tar --null --no-recursion -T - -czf "$tmp/delivery.tar.gz"
mkdir "$tmp/source"
tar -xzf "$tmp/delivery.tar.gz" -C "$tmp/source"
(
    cd "$tmp/source"
    for check in PRJ-002 PRJ-003 PRJ-004; do
        python3 -m harness.acceptance.g0 "$check"
    done
    bash -n deployment/lab.sh
    bash -n harness/acceptance/check_demo.sh
    bash -n simulation/gui/stream_rviz.sh
    test -s simulation/gui/Dockerfile.stream
    python3 - <<'EOF'
from pathlib import Path
from xml.etree import ElementTree
page = Path("cloud/frontend/index.html").read_text()
for asset in ("agentic-rack.svg", "go2.svg"):
    assert f"/static/hardware/{asset}" in page
    ElementTree.parse(Path("cloud/frontend/assets/hardware") / asset)
EOF
    test -s harness/reports/G5-acceptance.md
)
mv "$tmp/delivery.tar.gz" .run/embodied-firewall-mvp.tar.gz
sha256sum .run/embodied-firewall-mvp.tar.gz
