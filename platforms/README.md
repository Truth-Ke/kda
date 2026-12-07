# MetaX platform adapter

This directory is the MetaX hardware adaptation. It is not part of the KDA
operator workflow: it implements the environment, device, clock and profiling
facts that a task needs on this platform, behind the small `get_backend`
factory.

## Boundary

- The operator core (`scripts/`, `prompts/`) owns the task workflow, stages and
  evidence. It calls `platforms.get_backend("metax")`; it does not contain
  MetaX specifics.
- The RSI harness (`rsi/`) imports the same factory for its probes.
- This directory imports neither `scripts/` nor `rsi/`.

## Layout

```
platforms/
  __init__.py          # get_backend factory (one platform, no plugin registry)
  base.py              # PlatformBackend Protocol and value types
  metax.py             # MetaX implementation: env merge, device visibility,
                       # probe, clock, profiling
  docs/metax-platform.md   # validated platform facts and build/benchmark rules
  evidence/c500-api-surface/  # raw probe evidence behind the platform facts
  tests/               # adapter tests
```

## Platform facts are not KDA bugs

The tests and docs record properties such as `cucc`/`mxcc` binaries not being
byte-reproducible, `mcTracer` RPC availability and `mcProfiler` delivery. The
operator core detects and declares these; it does not try to fix them. See
`metax-eval/round-cont-opt/KDA_SCOPE_REFLECTION.md` for the issue history.

## Usage

The adapter is imported by the operator CLI after the repository root is added
to `sys.path`:

```bash
python3 scripts/kda.py probe --platform metax --output runs/run_001/environment.json
```

The platform contract lives in `base.py`; a second platform would add one
module and one branch in `get_backend`, as documented in `__init__.py`.