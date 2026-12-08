#!/usr/bin/env bash
set -euo pipefail

if [[ ${1:-} == --help ]]; then
    cat <<'USAGE'
Usage: collect_evidence.sh LABEL COMMAND [ARG...]
Run COMMAND in the caller's directory and preserve output and exit status in
harness/reports/local. LABEL accepts letters, digits, dot, underscore and hyphen.
Exit: the command's status, 2 for invalid arguments, or 1 for a collection error.
USAGE
    exit 0
fi
if [[ $# -lt 2 || ! $1 =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$ ]]; then
    printf 'Invalid arguments. See collect_evidence.sh --help.\n' >&2
    exit 2
fi

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
label=$1
shift
umask 077
mkdir -p -- "$root/harness/reports/local"
record=$(mktemp -d -- "$root/harness/reports/local/$label.XXXXXXXX")
printf 'Evidence directory: %s\n' "$record"

set +e
"$@" 2>&1 | tee -- "$record/output.txt"
statuses=("${PIPESTATUS[@]}")
set -e
if (( statuses[1] != 0 )); then
    printf 'Evidence collection failed.\n' >&2
    exit 1
fi
printf '%s\n' "${statuses[0]}" > "$record/exit-status"
exit "${statuses[0]}"
