#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.."
python3 - <<'PY'
import re
from pathlib import Path

report = Path("docs/architecture/threat-model.md").read_text()
assert Path("harness/reports/G2-hardware.txt").is_file()
for name in ("冒用", "重放", "中间人", "过期", "越权", "降级", "撤销", "审计"):
    assert name in report, f"missing threat or control: {name}"
ids = set(re.findall(r"(?:SEC|HIL)-\d{3}", report))
for task in ids:
    assert len(list(Path("tasks").glob(f"*/{task}.md"))) == 1, task
print(f"PASS threat model mapped to {len(ids)} existing acceptance cards")
PY
