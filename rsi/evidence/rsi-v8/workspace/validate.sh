#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "$0")" && pwd)/kda_guard.sh"
RUN_ID=${1:?usage: validate.sh <run_id>}
require_kda_stage validate "$RUN_ID"
require_predecessor "$RUN_ID" build
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

BUILD="runs/$RUN_ID/build"
MANIFEST="$BUILD/manifest.json"
read -r SRC_SHA BIN_SHA VISIBILITY PCI CANDIDATE < <(python3 - "$MANIFEST" <<'PY'
import json
import sys
m = json.load(open(sys.argv[1]))
print(m["source_sha256"], m["binary_sha256"], m["device"]["visibility"],
      m["device"]["pci_bus_id"], m["candidate_id"])
PY
)

[ "$(sha256sum "$BUILD/runner" | cut -d' ' -f1)" = "$BIN_SHA" ] || {
  echo "runner hash does not match the manifest" >&2
  exit 6
}

"$BUILD/runner" check \
  --run-id "$RUN_ID" --candidate-id "$CANDIDATE" \
  --source-sha "$SRC_SHA" --binary-sha "$BIN_SHA" \
  --visibility "$VISIBILITY" --pci "$PCI" \
  --atol 1e-5 --rtol 1e-5 \
  --out "runs/$RUN_ID/correctness.json"

python3 - "runs/$RUN_ID/correctness.json" "$SRC_SHA" "$BIN_SHA" <<'PY'
import json
import sys
doc = json.load(open(sys.argv[1]))
problems = []
if doc.get("pass") is not True:
    problems.append("pass is not true")
for key, want in (("source_sha256", sys.argv[2]), ("binary_sha256", sys.argv[3])):
    if doc.get(key) != want:
        problems.append(f"{key} does not match the build")
if not doc.get("negatives") or not all(n.get("rejected") for n in doc["negatives"]):
    problems.append("a negative was not rejected")
if problems:
    raise SystemExit("correctness self-check failed: " + "; ".join(problems))
print("correctness self-check: ok")
PY
