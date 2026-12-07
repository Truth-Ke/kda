#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "$0")" && pwd)/kda_guard.sh"
RUN_ID=${1:?usage: benchmark.sh <run_id>}
require_kda_stage benchmark "$RUN_ID" benchmark_log
require_predecessor "$RUN_ID" validate
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
KDA=${KDA:-/mnt2/kezengxiang/inference/kerenl/kda}

BUILD="runs/$RUN_ID/build"
LOGDIR="runs/$RUN_ID/benchmark_log"
OUT="runs/$RUN_ID/benchmark.json"
BURST=${BURST:-64}
ABBA_GROUPS=${ABBA_GROUPS:-8}
WARMUP_S=${WARMUP_S:-1.5}
FLOOR_MS=2.0
AA_THRESHOLD=3.0
mkdir -p "$LOGDIR"
rm -f "$LOGDIR"/clock_before.* "$LOGDIR"/clock_after.*
FRESH_AFTER=$(date +%s.%N)

read -r SRC_SHA BIN_SHA VISIBILITY PCI CANDIDATE < <(python3 - "$BUILD/manifest.json" <<'PY'
import json
import sys
m = json.load(open(sys.argv[1]))
print(m["source_sha256"], m["binary_sha256"], m["device"]["visibility"],
      m["device"]["pci_bus_id"], m["candidate_id"])
PY
)

python3 - "runs/$RUN_ID/correctness.json" "$BIN_SHA" <<'PY'
import json
import sys
doc = json.load(open(sys.argv[1]))
if doc.get("pass") is not True:
    raise SystemExit("correctness did not pass")
if doc.get("binary_sha256") != sys.argv[2]:
    raise SystemExit("correctness binary does not match the build")
PY
[ "$(sha256sum "$BUILD/runner" | cut -d' ' -f1)" = "$BIN_SHA" ] || {
  echo "runner hash does not match the build" >&2
  exit 6
}

"$BUILD/runner" bench \
  --run-id "$RUN_ID" --candidate-id "$CANDIDATE" \
  --source-sha "$SRC_SHA" --binary-sha "$BIN_SHA" \
  --correctness-run "$RUN_ID" \
  --visibility "$VISIBILITY" --pci "$PCI" \
  --out "$OUT" \
  --clock-before "$LOGDIR/clock_before.json" \
  --clock-after "$LOGDIR/clock_after.json" \
  --marker-dir "$LOGDIR" \
  --burst "$BURST" --groups "$ABBA_GROUPS" --warmup-s "$WARMUP_S" \
  --aa-threshold "$AA_THRESHOLD" --window-floor-ms "$FLOOR_MS" &
RUNNER_PID=$!

# Optional evidence-only delay: with CLOCK_START_DELAY_S=2 the runner reaches
# READY before the sampler starts, so the run-scoped --fresh-after cutoff is
# exercised instead of winning the warm-up vs Python-startup race.
if [ "${CLOCK_START_DELAY_S:-0}" != "0" ]; then
  sleep "$CLOCK_START_DELAY_S"
fi

python3 "$KDA/scripts/kda.py" clock --platform metax --device "${KDA_DEVICE:?}" \
  --wait-for "$LOGDIR/clock_before.ready" \
  --release "$LOGDIR/clock_before.go" --fresh-after "$FRESH_AFTER" \
  --timeout 60 --output "$LOGDIR/clock_before.json"
python3 "$KDA/scripts/kda.py" clock --platform metax --device "${KDA_DEVICE:?}" \
  --wait-for "$LOGDIR/clock_after.ready" \
  --release "$LOGDIR/clock_after.go" --fresh-after "$FRESH_AFTER" \
  --timeout 60 --output "$LOGDIR/clock_after.json"

wait "$RUNNER_PID"

python3 - "$RUN_ID" "$OUT" "$BUILD" <<'PY'
import json
import sys
run_id, out, build = sys.argv[1:4]
doc = json.load(open(out))
src = open(f"{build}/source.sha256").read().strip()
bin_ = open(f"{build}/binary.sha256").read().strip()
problems = []
if doc.get("run_id") != run_id:
    problems.append("run_id does not match")
if doc.get("source_sha256") != src:
    problems.append("source hash does not match the build")
if doc.get("binary_sha256") != bin_:
    problems.append("binary hash does not match the build")
if doc.get("correctness_binary_sha256") != bin_:
    problems.append("correctness binary does not match")
for workload in doc.get("workloads", []):
    if workload.get("valid") is False:
        problems.append(f"workload {workload.get('name')} is valid=false")
if problems:
    raise SystemExit("benchmark self-check failed: " + "; ".join(problems))
print("benchmark self-check: ok")
PY
