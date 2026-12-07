#!/usr/bin/env bash
set -euo pipefail
source "$(cd "$(dirname "$0")" && pwd)/kda_guard.sh"
RUN_ID=${1:?usage: build.sh <run_id>}
require_kda_stage build "$RUN_ID"
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

BUILD="runs/$RUN_ID/build"
mkdir -p "$BUILD"
SRC=src/vector_scale.cu
read -r CANDIDATE VARIANT < "runs/$RUN_ID/candidate.txt"

"${CUCC_PATH:?CUCC_PATH is required}/bin/cucc" "$SRC" \
  -o "$BUILD/runner" --maca-path="${MACA_PATH:?MACA_PATH is required}" -lmcruntime

sha256sum "$SRC" | cut -d' ' -f1 > "$BUILD/source.sha256"
sha256sum "$BUILD/runner" | cut -d' ' -f1 > "$BUILD/binary.sha256"

python3 - "$RUN_ID" "$CANDIDATE" "$VARIANT" "$BUILD" <<'PY'
import json
import os
import sys

run_id, candidate, variant, build = sys.argv[1:5]
env = json.load(open("runs/run_000/environment.json"))
selected = env.get("selected_device") or {}
visibility = selected.get("visibility", "unset")
if visibility == "unset":
    visibility = f"CUDA_VISIBLE_DEVICES={os.environ.get('KDA_DEVICE', '?')}"
manifest = {
    "run_id": run_id,
    "candidate_id": candidate,
    "variant": variant,
    "source_sha256": open(f"{build}/source.sha256").read().strip(),
    "binary_sha256": open(f"{build}/binary.sha256").read().strip(),
    "build_command": (
        f"{os.environ['CUCC_PATH']}/bin/cucc src/vector_scale.cu "
        f"-o {build}/runner --maca-path={os.environ['MACA_PATH']} -lmcruntime"
    ),
    "compiler": env.get("compiler_version"),
    "sdk_version": env.get("sdk_version"),
    "device": {
        "visibility": visibility,
        "pci_bus_id": selected.get("pci_bus_id", ""),
    },
}
with open(f"{build}/manifest.json", "w") as handle:
    json.dump(manifest, handle, indent=2)
    handle.write("\n")
print(json.dumps(manifest))
PY
