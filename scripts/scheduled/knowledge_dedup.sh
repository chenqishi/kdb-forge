#!/usr/bin/env bash
set -euo pipefail

dedup_root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
cd "$dedup_root"
export PYTHONPATH="$dedup_root/src:${PYTHONPATH:-}"
dedup_python=${KDB_PYTHON:-$dedup_root/.venv/bin/python}
mkdir -p log/dedup_schedule private/dedup
dedup_log="log/dedup_schedule/$(date +%Y%m%d_%H%M%S).log"

# Keep the process in the foreground; the lock covers submission and monitoring.
exec flock -n -E 75 private/dedup/schedule.lock "$dedup_python" \
    -m kdb.entrypoints.scheduled.knowledge_dedup "$@" >>"$dedup_log" 2>&1
