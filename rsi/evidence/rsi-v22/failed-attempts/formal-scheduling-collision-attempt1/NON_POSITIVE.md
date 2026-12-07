# Non-positive development attempt

The first formal campaign invocation was stopped during the mctlass
`run_001` build guard pre-phase. The mcoplib determinism probe was still
compiling (a live `cucc` process) and the build guard's toolchain scan treats
every live MetaX compiler driver as contention, so the 120 s idle wait would
have failed the stage. The harness was stopped before the build command ran:
no build, validation, benchmark or duel result from this attempt is counted.
The freeze check for the label `mctlass-dense-gemm-run_001-build` (seq 3,
passed) and the run's attempt marker are preserved; the campaign was restarted
after the probe exited. The final run reuses the same frozen manifest, freeze
and preflight.
