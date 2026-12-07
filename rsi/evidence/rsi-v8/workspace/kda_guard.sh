#!/usr/bin/env bash
# Formal-run provenance guard for the v8 validation workspace.

require_kda_stage() {
  stage=$1 run_id=$2 log_name=${3:-$1}
  case "$run_id" in run_dev*) return 0 ;; esac
  if [ "${KDA_STAGE:-}" != "$stage" ]; then
    echo "formal run $run_id requires: kda.py run --stage $stage" >&2
    exit 6
  fi
  case "${KDA_LOG_DIR:-}" in
    */runs/"$run_id"/"$log_name") ;;
    *) echo "KDA_LOG_DIR does not end with runs/$run_id/$log_name" >&2; exit 6 ;;
  esac
}

require_predecessor() {
  run_id=$1 stage=$2
  case "$run_id" in run_dev*) return 0 ;; esac
  local log="runs/$run_id/$stage"
  if [ ! -f "$log/artifacts.json" ] || [ ! -f "$log/command.json" ]; then
    echo "missing $stage evidence under $log" >&2
    exit 6
  fi
  if ! python3 - "$log/command.json" <<'PY'
import json
import sys
record = json.load(open(sys.argv[1]))
code = record.get("exit_code", record.get("returncode"))
raise SystemExit(0 if code == 0 else 1)
PY
  then
    echo "$stage did not exit 0" >&2
    exit 6
  fi
}
