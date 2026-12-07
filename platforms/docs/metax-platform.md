# MetaX Platform Guide

This document is the platform contract behind `platforms/metax.py`.
It covers the target environment, the backend interface, build paths,
benchmark rules and profiling tool delivery. It deliberately does not contain
operator knowledge; that lives in `skills/MetaX-KernelWiki`.

## Target environment

| Item | First-version target |
| --- | --- |
| Chip | MetaX C500 (C550 is a separate validation target, not inherited) |
| SDK | MXMACA (validated on 3.8.2.6) |
| Driver | KMD reported by `mx-smi --show-version` |
| Compiler | cu-bridge `cucc` (validated on 1.0.0, `890c70f3aa`) |
| Runtime | `libmcruntime` from `$MACA_PATH/lib` |
| Framework | mcPyTorch, when a task needs a Python extension |
| Container | Not recorded by probe; the task records it if needed |

`scripts/kda.py probe` records the device model/count, driver/SDK versions,
compiler/tool paths and Python/PyTorch. It also records the `mx-smi -L`
device list (`index`, `model`, `pci_bus_id`, `uuid`) and `selected_device` for
a single visibility token, so the physical identity is available without a
second task-side query. `selected_device.visibility` names the variable that
selected the device; `selected_device.visibility_vars` keeps every visibility
variable present in the ambient environment. It does not record container identity.
Do not hard-code one container's paths as global constants; `MACA_PATH`,
`CUCC_PATH` and `CUDA_PATH` are read from the environment with `/opt/maca` only
as a fallback. `probe` records the normalized `chip` (`C500`) and the raw
`chip_raw` (`MXC500`) so contract joins and provenance both work.
A separate `scripts/kda.py clock` records the current XCORE/MC/VPU clocks
(numeric MHz plus an `xcore_state` class) for every GPU and the
visibility-selected device; it is a benchmark-state probe, not part of the
one-shot environment snapshot.

## Backend interface

`PlatformBackend` has exactly three methods:

| Method | Responsibility |
| --- | --- |
| `probe()` | Identify device, driver/SDK, compiler and profiling tools; return `EnvironmentSnapshot` |
| `prepare_env(base_env)` | Return a new environment with MetaX paths merged in; raise `RuntimeError` on an invalid SDK path |
| `profile(spec)` | Run the requested profiling tool and save raw evidence; return `ProfileResult` with `completed` / `manual_required` / `unavailable` / `failed` |

Build, validation and benchmark are **not** backend methods. Their semantics
belong to the Task Contract, because they depend on the operator, language and
workload, not on the platform. `scripts/command_runner.py` executes those
commands and records command/exit/stdout/stderr/duration.

`get_backend("metax")` is the only factory branch. There is no plugin registry,
entry-point scanning or compiler/runtime/profiler inheritance tree.

## Environment merging

`prepare_env` follows these rules:

- Explicit `MACA_PATH`, `CUCC_PATH`, `CUDA_PATH` win over defaults.
- A set-but-missing path is an error with a precise message.
- `PATH` and `LD_LIBRARY_PATH` are extended, never replaced; original entries
  stay present.
- The returned mapping is a new dict; the caller's environment is not mutated.
- Only `MACA_PATH`, `CUCC_PATH`, `CUDA_PATH`, `PATH`, `LD_LIBRARY_PATH` and
  the visible-device variables (when set) are recorded in `selected_env` (no
  secrets, no unrelated variables). `ambient_env` records the same keys before
  merging.

## Device selection

MACA has two selection layers, and they use different indices:

- `MACA_VISIBLE_DEVICES` / `CUDA_VISIBLE_DEVICES` filter and **renumber** the
  visible set. With `CUDA_VISIBLE_DEVICES=2` the process sees one device,
  logical 0, whose `mcGetDeviceProperties().pciBusID` is the physical GPU 2
  (`0x0e` on this host). `MACA_VISIBLE_DEVICES=1` gives logical 0 on physical
  GPU 1 (`0x09`).
- `mcSetDevice(n)` selects logical device `n` within the visible set. If the
  visibility list has one entry, only logical 0 exists; `mcSetDevice(1)`
  returns `mcErrorInvalidDevice`.

`mcGetDevice()` returns the **logical** index, not the physical index. Record
both the visibility variables and the physical identity (`pciBusID` or UUID)
for provenance; never infer physical identity from the logical index alone.
`probe.selected_device` already carries this mapping when the filter has one
token; a multi-device filter is left unresolved, and the task must query the
device it actually uses. Pass `--device N` to `kda.py probe|clock|run`; it pins
both visibility variables for the operation or child and records `KDA_DEVICE`,
so a formal stage does not depend on the ambient environment. The runtime's `cudaDeviceProp.pciBusID` can be
renumbered by the filter: one task saw `0000:00:07.4` under visibility 7 while
mx-smi reported the physical `0000:3c:00.0`. Keep the probe's bus as the
physical identity and record the runtime value separately; the two spellings
disagreeing is not a run failure.
For multi-agent runs, either give each process its own visibility filter or
call `mcSetDevice(n)` while all devices are visible; the latter needs no
filter. The probe's `device_count` comes from `mx-smi` and can exceed the
runtime-visible count when a filter is set, so record the filter explicitly.
`mcGetDevice()` can also return `mcErrorInvalidValue` in some contexts even
when `mcSetDevice` and `mcGetDeviceProperties` work.

## Build paths

The plan requires two validated build paths.

### Standalone CUDA-compatible `.cu`

```bash
mkdir -p build
"$CUCC_PATH/bin/cucc" kernel.cu -o build/kernel --maca-path="$MACA_PATH" -lmcruntime
```

Validated on C500: compiles and runs (wave size 64). `cucc` does not create the
`-o` parent directory; create it first. `cucc` rejects `-o` with multiple
inputs (`cannot specify -o when generating multiple output files`): compile
one `.cu` translation unit, or compile objects and link them. `-std=c++17` is
accepted; `if constexpr` warns as a C++17 extension under the default dialect.
`cucc` is not on the ambient PATH in this container; it is on PATH inside `kda.py run` because `prepare_env`
prepends `$CUCC_PATH/bin`. A direct shell or Makefile must use the absolute
path (or export the merged environment first). Both the plain form and
`-x maca` work; the task Makefiles use `-x maca`.

### CUDA-compatible API surface

Validated on C500 with the standalone line and no extra include or link flags
(probe source and outputs: `platforms/evidence/c500-api-surface/`):

| Surface | Validated spelling |
| --- | --- |
| Headers | `#include <cuda_runtime.h>`, `#include <cuda_bf16.h>` |
| BF16 | `__nv_bfloat16`, `__float2bfloat16_rn`, `__float2bfloat16`, `__bfloat162float` |
| Memory | `cudaMalloc`, `cudaFree`, `cudaMemcpy`, `cudaMemset` |
| Events | `cudaEventCreate`, `cudaEventRecord`, `cudaEventSynchronize`, `cudaEventElapsedTime`, `cudaDeviceSynchronize` |
| Device | `cudaGetDeviceCount`, `cudaGetDeviceProperties` (`pciBusID`, `sharedMemPerBlock`, `multiProcessorCount`) |

The native runtime surface is `<mcr/mc_runtime_api.h>` with `mc*` names. A
standalone task may use either surface; the `cuda*` bridge names above are the
ones validated at compile and run time. `cudaGetDeviceProperties` is
host-side; a call from `__global__` code does not compile. Do not infer that
every CUDA runtime API is bridged; test the specific symbol.

The bridged `cudaEventElapsedTime` signature is
`mcError_t wcudaEventElapsedTime(float *ms, mcEvent_t start, mcEvent_t end)`:
the duration is a `float*`, while the CUDA runtime documents `double*` (see
`/opt/maca/tools/cu-bridge/include/bridge/runtime/cuda_runtime_wrapper.h`).
A `double*` argument does not compile; store into a `float` and widen.

The bf16 pair intrinsics `__bfloat1622float2` and
`__float22bfloat162_rn` compile and work on this install. The raw-payload
extractors do not: `__bfloat162ushort` is absent from the bridged
`cuda_bf16.h`, so a two-byte bf16 payload is read with `memcpy` into a
`uint16_t` rather than with that intrinsic.

`__launch_bounds__(threads, minBlocksPerAP)` compiles but MACA ignores the
second argument with
`warning: set minimum blocks' number is illegal in Maca and the value will be ignored`.
Use the one-argument form in portable code. The Wiki's mcoplib snippets that
use the two-argument form do not port verbatim.

### PyTorch Extension

```python
from torch.utils.cpp_extension import load
module = load(name="probe", sources=["probe.cu"])
```

The mcPyTorch environment sets `CUDA_PATH=/opt/maca/tools/cu-bridge`; it does
not set `CUDA_HOME`, and torch resolves its own `CUDA_HOME` from `CUDA_PATH`.
The build uses the cu-bridge `nvcc` wrapper and links with the cu-bridge `gnu`
driver. Validated facts:

- Device code must be in a `.cu` source; a `.cpp` file is compiled by the host
  compiler and fails on kernel syntax.
- The wrapper compiles with `-gencode=arch=compute_80,code=sm_80` in this
  environment.
- A minimal extension imports and runs on the default and a non-default torch
  stream.

### Architecture identifiers

CUDA-compatible architecture (`sm_80`) and MACA native offload targets
(`xcore1000` / `xcore1500` / `xcore1600`) are different identifiers. Record
which one a build used; do not build a fat binary in the first version and do
not treat `sm_80` as universal across MetaX models. The standalone task
Makefiles pass no arch flag; on this C500 install the binaries contain
`xcore1000`. The Wiki pages differ on whether `--offload-arch=xcore1000` is
required, so record the resolved target if a build adds it.

### mcTlass / TileLang / mcTriton

These are task-level language choices, not separate backends. Their build
commands and constraints come from the task and the Wiki. Keep one MetaX
backend.

## Correctness rules

- A correctness or benchmark claim is bound to the run-scoped source and
  binary hashes written by the build stage; a rebuild requires a new validate
  run before the benchmark is valid.
- Compare the full output against an independent reference; cosine similarity
  is an auxiliary metric, never the gate.
- Record max absolute error, max relative error, RMS error, non-finite count,
  cosine and the normalized margin `max |a-e| / (atol + rtol*|e|)`; the margin
  is the gate and must be reported for the passing cases and the negatives.
- Tolerances are operator-specific and calibrated from the baseline plus a
  negative case, then frozen before candidate timing. The plan may carry a
  provisional tolerance before the baseline exists; the baseline correctness
  run is what calibrates it, and the frozen value must be recorded before any
  candidate is timed. Do not compare tolerances across dtypes or accumulation
  orders without saying so.
- Cover small, typical, large, non-aligned and tail shapes; exact-compare
  indices, masks, top-k and grouping metadata.
- Use mcSanitizer on the debug path (first validation, traps, suspected
  out-of-bounds or leaks), not in formal benchmark runs.

## Benchmark rules

- The task benchmark script uses MACA device-side timing (events on the stream
  that executes the kernel) with an explicit synchronization boundary. Host
  wall time is only reported as operator latency when synchronized and labeled.
- Warm up to stability by device work, not by host time. A host-clock loop
  that enqueues launches without synchronizing can pile up 100k kernels; with
  a ~3 ms kernel a 100 ms warm-up becomes ~10 minutes of backlog. Bound the
  warm-up with an event window or synchronize every few launches. Prefer
  warming with the measured workload itself.
- XCORE idles near 428 MHz and ramps through 600-1125 MHz under sustained
  load (round-6 tasks observed 600, 685, 900, 960, 1000, 1066 and 1125 MHz;
  the ramp appears within ~1-2 s and decays after a few seconds idle). A
  compute-bound kernel measured 18.5 us/launch at 428 MHz and 12.3 us at
  1125 MHz, a 50% swing, while a memory-bound kernel changed little. Classify
  readings as idle <=500 MHz, intermediate 500-899 MHz, boost >=900 MHz;
  exact equality is too strict, and a ratio measured across classes is not
  comparable. Formal benchmark evidence requires both timed-region samples in
  the boost class; an idle or intermediate reading means the timed region had
  not reached the steady state. `kda.py clock` returns numeric `xcore_mhz`
  plus `xcore_state`.
  Sample after the warm-up and before the first timed window, and again after
  the last window while the workload is still warm; a post-exit sample can
  catch the 1125→428 decay (1066 MHz was observed) and falsely reject a valid
  run. Keep a pre-warm idle reading separately. Keep the GPU warm across an
  external sample with the `kda.py clock --wait-for READY --release GO`
  handshake: the runner touches READY, spins on GO while it keeps running the
  measured workload, and starts the timed windows after GO; repeat after the
  last window. Remove READY/GO before launching the runner and record the
  removal epoch; pass it to both samples as `--fresh-after EPOCH`. `kda.py
  clock` then refuses only a marker older than the cutoff, and accepts a READY
  touched by the current runner during sampler startup. Without the cutoff,
  any pre-existing marker is refused. A stale READY samples before the warm
  state and a stale GO releases the runner early. The runner's spin needs its
  own timeout. Reading the same
  `mx-smi --show-clock` values in-process is equivalent and avoids the
  handshake. The board power limit is 350 W; a 400 ms + 200 ms FMA warm-up
  reproduced the slow state, so added compute-heavy warm-up can be
  counter-productive.
- Run multiple independent windows; report median, min, max and variation; use
  A/A noise to decide whether a candidate difference is real. Declare the A/A
  threshold per workload before the baseline; if the measured A/A exceeds it,
  the run is invalid, not a reason to widen the gate. For a 3% gate on a
  launch-overhead-dominated workload, 200 us is often too small: a 33x37
  workload measured 4.998% A/A at a 1 ms window floor and 0.505% at 2 ms.
  Plan >= 2 ms windows, or declare a larger threshold before the baseline.
  Record the raw per-window durations for both arms as `window_ms` and
  `baseline_window_ms`; `--window-floor-ms F` checks their minima and, above
  the 0.2 ms schema floor, requires both arrays. Per-call `samples` are
  window / burst and cannot substitute for the raw windows.
- Static shared memory decides occupancy: a 42 KiB allocation on a 64 KiB/AP
  device permits one block per AP and capped a bandwidth-bound kernel at
  ~190 GB/s; the same access pattern at ~6 KiB reached ~1 TB/s. Keep the
  shared footprint small for bandwidth-bound kernels and measure occupancy
  rather than assuming the nominal limit.
- Never mix compile, first-JIT, allocation or initialization into steady-state
  latency.
- Measure the event-timer floor with an empty kernel instead of assuming a
  number. On this host the bare event pair measured ~10.2 us, one empty launch
  inside a pair ~18.2 us, and a 100-launch burst ~6.7 us/launch
  (`platforms/evidence/c500-api-surface/`). Repeated probes vary by several us
  (17.2/22.8 us for pair/launch in another run), and the first event window in
  a fresh process can be ~1 ms; warm up and discard the first window before
  measuring the floor. The first launch after an idle gap can also cost
  ~0.9 ms (measured on this host); do an untimed wake launch before every
  timed window, or the first window of a tiny-kernel split is garbage. For
  kernels below roughly 20 us, use a
  burst of launches inside one event pair and divide by the burst. Calibrate
  one burst per workload: find each arm's minimum burst that reaches the
  window minimum, use the larger burst for both arms, and re-time both. A
  per-variant burst changes the per-launch overhead and biases the ratio.
  Record the shared value as `burst` and the per-arm calibration minima as
  `burst_candidate_min` / `burst_baseline_min`; an A/A re-time may raise
  `burst`, never the gate.
  Prefer same-process interleaved A/B when SM clocks drift between
  processes; `mx-smi` does not expose a clock lock here. A cross-run
  comparison of two separately launched processes is not valid when the
  observed drift exceeds the A/A noise; use an in-process incumbent duel or
  state that the comparison is not comparable.
- Formal benchmark and hardware-counter profiling never run together.
- Every benchmark records source hash, build command, binary hash, environment
  snapshot and workload. One probe measured identical binaries for the same
  source path, flags and filename across output directories, but a round-6
  task observed different binaries (`1f2b13e8` vs `151c1c8d`, same size) when
  only the `-o` path changed. Do not assume reproducibility across output
  paths, source paths, SDK or compiler versions; record the exact build
  command and treat the per-run binary hash as the measured-artifact pin.
  Re-run correctness and record the new hash after any rebuild before making
  a new performance claim.

## Profiling rules

| Tool | Question | First-version handling |
| --- | --- | --- |
| mcTracer | kernel/runtime timeline | wrapped around the target command; raw trace saved under `profile/raw/`; version recorded; check the viewer before writing a parser |
| mcProfiler | hardware resource/bottleneck view | manual-only in the first version: whether detected or not, report `manual_required` with the tool path (or "not installed") and ask the operator to attach the tool's report; never fabricate metrics |
| mcSanitizer | trap, illegal access, leak | called from a task's optional diagnose command; not part of performance measurement |

A missing or unreachable profiler is an environment limitation, not a kernel
failure. `scripts/kda.py profile` exits `3` for `manual_required`/`unavailable`
and `4` for `failed`.

## Validated environment notes (2026-12-04/05)

- 8 × MetaX C500, mx-smi 2.3.4, MACA 3.8.2.6, KMD 2.15.9, BIOS 1.25.1.0.
- cucc/mxcc 1.0.0 (`890c70f3aa`); mxcc binary lives under
  `$MACA_PATH/mxgpu_llvm/bin/`.
- mcTracer exists but its RPC endpoint was unreachable in this container
  (`Rpc connect timeout`), so trace collection reports `failed`.
- mcProfiler is not delivered in this install; `profile --tool mcprofiler`
  reports `manual_required`.
- mcSanitizer exists at `$MACA_PATH/tools/mcSanitizer/bin/mcSanitizer`; it is a
  task diagnose tool, not a performance measurement tool. No sanitizer result
  is claimed here.
- `MACA_VISIBLE_DEVICES=1` and `CUDA_VISIBLE_DEVICES=2` do filter the visible
  set and renumber the selected physical device to logical 0: `mcGetDevice()`
  reports 0 while `mcGetDeviceProperties().pciBusID` is `0x09` (physical 1) and
  `0x0e` (physical 2). With both variables set, only logical 0 exists and
  `mcSetDevice(1)` returns `mcErrorInvalidDevice`. Record the visibility
  variables and the bus id; `mcGetDevice` alone is not physical provenance.
  One task binary also saw `mcGetDevice()` return `mcErrorInvalidValue` while
  `mcSetDevice` and `mcGetDeviceProperties` worked.
- `probe` records `chip: C500` and `chip_raw: MXC500`; use `chip` for Task
  Contract joins and keep `chip_raw` for provenance.
- Measured on 2026-12-04 with the probes under `platforms/evidence/c500-api-surface/`:
  bare event pair 10.24 us, one empty launch inside a pair 18.18 us,
  100-launch burst 6.73 us/launch (medians, GPU 4). The first two are event
  and launch overhead; only the burst value behaves like steady-state
  launch throughput.
- Two cucc builds of the same source, flags and source filename produced the
  same sha256 in three different directories. Changing the source filename
  changed the binary. Treat source path and flags as part of the build
  identity, and still record the binary hash.
- `cuda_runtime.h`, `cuda_bf16.h`, `__nv_bfloat16`, the `cuda*` memory/event/
  device APIs and `cudaDeviceProp.pciBusID` all compile and run with the
  standalone line and no extra `-I`/`-l` flags.
- `cucc` does not create the `-o` parent directory; the build script must
  `mkdir -p` it. It also rejects `-o` with multiple input files; use one `.cu`
  translation unit or link objects.
- `cudaGetDeviceProperties` is host-side; device-side calls do not compile.
- Event-pair, launch and burst timings drift by several us between runs; treat
  the numbers above as one host's observations and calibrate per run.

These notes describe one environment; re-run `probe` and re-validate on C550 or
a different SDK before extending any conclusion.

## Out of scope (first version)

- A second MetaX adapter or a second kernel workflow.
- Copying Wiki Markdown, schema or indices into this repository.
- An NVIDIA backend, NCU compatibility layer or NVIDIA architecture targets.
- Automatic Wiki modification, a vector database or a Candidate database.
- Multi-agent orchestration, task queues or background services.
- Normalizing mcProfiler raw data into a unified metric schema.
