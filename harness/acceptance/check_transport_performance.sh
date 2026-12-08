#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd -- "$root"
board=${EFW_RK_HOST:-192.168.0.49}
identity=${EFW_RK_IDENTITY:-$HOME/.ssh/embodied_firewall_rk3588}
[[ -f $identity ]] || { printf 'RK3588 identity unavailable\n' >&2; exit 2; }
logdir="$root/harness/reports/local/tst-003"
mkdir -p "$logdir"
for mode in plaintext mTLS; do
    options=()
    if [[ $mode == mTLS ]]; then options=(--secure); fi
    printf 'Measuring %s via real RK3588\n' "$mode"
    if ! harness/acceptance/check_hil.sh --benchmark "${options[@]}" \
        --rk-host "$board" --rk-identity "$identity" >"$logdir/$mode.txt" 2>&1; then
        printf 'Benchmark %s failed; inspect %s/%s.txt\n' "$mode" "$logdir" "$mode" >&2
        exit 1
    fi
done
python3 - "$logdir" "$root/harness/reports/TST-003-performance.json" <<'PY'
import json,sys
from pathlib import Path
source,target=map(Path,sys.argv[1:])
metrics=[]
for name in ('plaintext','mTLS'):
    records=[json.loads(line.removeprefix('PERF_JSON ')) for line in
             (source/f'{name}.txt').read_text().splitlines() if line.startswith('PERF_JSON ')]
    if len(records)!=1 or records[0]['count']!=40:
        raise SystemExit(f'invalid {name} benchmark samples')
    metrics.extend(records)
target.write_text(json.dumps({'measurement':'sequential HTTP status command over real RK3588',
                              'limitations':'response payload throughput is not raw TCP capacity; CPU values are process ticks, memory is sampled RSS',
                              'runs':metrics},ensure_ascii=False,indent=2)+'\n')
for run in metrics:
    print(f"PASS {run['mode']}: P50={run['p50_ms']} P95={run['p95_ms']} P99={run['p99_ms']} ms; "
          f"{run['responses_per_s']} responses/s; cloud/gateway RSS={run['cloud_rss_kib_peak_sample']}/{run['gateway_rss_kib_peak_sample']} KiB")
PY
