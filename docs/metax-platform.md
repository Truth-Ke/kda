# MetaX Platform Guide

This document is the platform contract behind `scripts/platforms/metax.py`.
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
compiler/tool paths and Python/PyTorch. It does not record container identity.
Do not hard-code one container's paths as global constants; `MACA_PATH`,
`CUCC_PATH` and `CUDA_PATH` are read from the environment with `/opt/maca` only
as a fallback. `probe` records the normalized `chip` (`C500`) and the raw
`chip_raw` (`MXC500`) so contract joins and provenance both work.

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
"$CUCC_PATH/bin/cucc" kernel.cu -o kernel --maca-path="$MACA_PATH" -lmcruntime
```

Validated on C500: compiles and runs (wave size 64). `cucc` is not on the
ambient PATH in this container; it is on PATH inside `kda.py run` because
`prepare_env` prepends `$CUCC_PATH/bin`. A direct shell or Makefile must use
the absolute path (or export the merged environment first). Both the plain
form and `-x maca` work; the task Makefiles use `-x maca`.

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
- Warm up to stability; run multiple independent windows; report median, min,
  max and variation; use A/A noise to decide whether a candidate difference is
  real.
- Never mix compile, first-JIT, allocation or initialization into steady-state
  latency.
- Measure the event-timer floor with an empty kernel. For kernels below roughly
  20 us, use a burst of launches inside one event pair and divide by the burst,
  and prefer same-process interleaved A/B when SM clocks drift between
  processes; `mx-smi` does not expose a clock lock here.
- Formal benchmark and hardware-counter profiling never run together.
- Every benchmark records source hash, build command, binary hash, environment
  snapshot and workload. mxcc is not byte-reproducible: the binary hash pins
  the measured artifact, not a rebuild. Re-run correctness and record the new
  hash after any rebuild before making a new performance claim.

## Profiling rules

| Tool | Question | First-version handling |
| --- | --- | --- |
| mcTracer | kernel/runtime timeline | wrapped around the target command; raw trace saved under `profile/raw/`; version recorded; check the viewer before writing a parser |
| mcProfiler | hardware resource/bottleneck view | manual-only in the first version: whether detected or not, report `manual_required` with the tool path (or "not installed") and ask the operator to attach the tool's report; never fabricate metrics |
| mcSanitizer | trap, illegal access, leak | called from a task's optional diagnose command; not part of performance measurement |

A missing or unreachable profiler is an environment limitation, not a kernel
failure. `scripts/kda.py profile` exits `3` for `manual_required`/`unavailable`
and `4` for `failed`.

## Validated environment notes (2026-12-04)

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

These notes describe one environment; re-run `probe` and re-validate on C550 or
a different SDK before extending any conclusion.

## Out of scope (first version)

- A second MetaX adapter or a second kernel workflow.
- Copying Wiki Markdown, schema or indices into this repository.
- An NVIDIA backend, NCU compatibility layer or NVIDIA architecture targets.
- Automatic Wiki modification, a vector database or a Candidate database.
- Multi-agent orchestration, task queues or background services.
- Normalizing mcProfiler raw data into a unified metric schema.
