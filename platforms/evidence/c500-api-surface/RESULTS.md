# C500 platform surface probes — 2026-12-04

Host: MetaX C500, MACA 3.8.2.6, cucc 1.0.0 (`890c70f3aa`), KMD 2.15.9.
Build line in every case:

```bash
/opt/maca/tools/cu-bridge/bin/cucc <src>.cu -o <bin> --maca-path=/opt/maca -lmcruntime
```

## 1. CUDA-compatible API surface

`api_surface.cu` includes `<cuda_runtime.h>` and `<cuda_bf16.h>`, uses
`__nv_bfloat16`, `__float2bfloat16_rn`, `__bfloat162float`, `cudaMalloc`,
`cudaMemcpy`, `cudaEventCreate/Record/Synchronize/ElapsedTime`,
`cudaGetDeviceCount`, `cudaGetDeviceProperties` (`pciBusID`,
`sharedMemPerBlock`), and launches a kernel. Compiled with no extra `-I`/`-l`
flags:

```
OK name=MetaX C500 pci=0x32 smem=65536 ms=0.962048 bf16_7=8.0
```

Run on `CUDA_VISIBLE_DEVICES=4`; `pci=0x32` is physical GPU 4
(`0000:32:00.0` in `mx-smi -L`).

## 2. Build reproducibility

`repro/a/t.cu`, `repro/b/t.cu` and `/tmp/mxrepro/t.cu` are the same source
with the same filename and flags, built in three different directories:

```
5ff3e81fde1741cf6ec38783dfca1e569829822637d2eb05180baf95016042c9  repro/a/t
5ff3e81fde1741cf6ec38783dfca1e569829822637d2eb05180baf95016042c9  repro/b/t
5ff3e81fde1741cf6ec38783dfca1e569829822637d2eb05180baf95016042c9  /tmp/mxrepro/t
```

The binary is deterministic for this source/flags path. Changing the source
filename changes the binary (`api_surface` has a different hash), so the
source path and flags are part of the build identity.

## 3. Event-timer floor

`event_floor.cu`, 50 single pairs and 10 bursts of 100 empty launches, GPU 4:

```
single_us median=18.176 min=17.920 max=23.808
burst100_per_launch_us median=6.725 min=3.274 max=6.833
```

`event_floor3.cu`, pure event pair with no kernel:

```
empty_pair_us median=10.240 min=9.728 max=20.736
```

So: bare event pair ~10.2 us, one empty launch inside a pair ~18.2 us,
100-launch burst ~6.7 us/launch. The quoted "10.5–11.3 us floor" is the bare
pair, not the launch-timing floor. The burst value is launch-throughput-bound.

## 4. `__launch_bounds__` second argument

`launch_bounds.cu` with `__launch_bounds__(128, 2)` compiles (exit 0) and
warns:

```
warning: set minimum blocks' number is illegal in Maca and the value will be ignored [-Wmaca-min-blocks-per-multiprocessor]
```

The one-argument form is the portable form on this compiler.

## 5. Output directory

`cucc` does not create the `-o` parent directory; `-o build/runner` fails with
`ld: cannot open output file build/runner: No such file or directory` until
`build/` exists. The build script must `mkdir -p`.
