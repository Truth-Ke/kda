# Contributing

We welcome contributions to KDA MetaX through GitHub issues and pull requests.
For substantial changes to the workflow, backend or evidence rules, open an
issue first so the scope can be discussed. Keep changes focused, use English
for repository-facing content, and include validation or evidence relevant to
the change.

## Scope

- This repository owns the MetaX workflow, the platform backend, the CLI and
  the evidence rules. Operator source, datasets, benchmark logs and candidate
  artifacts belong to external task workspaces, not to this repository.
- NVIDIA-only skills, export tooling, architecture targets and benchmark
  wishlists are out of scope for this fork.
- The only knowledge source is the `skills/MetaX-KernelWiki` submodule. Do not
  copy or rebuild Wiki content here.
- Backend changes must keep `PATH`, `LD_LIBRARY_PATH`, `MACA_PATH`, `CUCC_PATH`
  and `CUDA_PATH` merge-safe and must not fabricate profiling evidence.

## Commit shape

History after the MetaX baseline (`56a12a2`) has two segments: `core:` commits
change operator functionality, then `rsi:` commits add the evaluation harness,
its tests and its records. Keep the segments in that order: `core:` first,
then `rsi:`. Spend each commit on a functional change and fold a structural
move into the commit that needs it.

- `core:` — `scripts/`, `platforms/`, `prompts/`, `tests/`, operator docs.
- `rsi:` — `rsi/`, the RSI tests, and campaign records under `rsi/docs` /
  `rsi/evidence`; raw campaign evidence may instead live in the external
  `metax-eval` repository.

Keep one meaning per commit: the code, its tests and its documentation land
together. The pre-rewrite history remains at `archive/v26-full-history`.

## Validation

Run the full suite before opening a pull request:

```bash
python3 -m pytest -q
```

It collects `tests/`, `platforms/tests/` and `rsi/tests/`. A backend change
should also be validated on a real MetaX environment with
`python3 scripts/kda.py probe --platform metax --output <path>` and, when
relevant, one `run`/`profile` invocation. Record the environment in the pull
request description.

## Licensing

By submitting a contribution, you agree that it may be distributed under the
applicable terms in [LICENSE](LICENSE):

- Documentation, prompts, skills-style content, and assets are licensed under
  CC-BY-4.0.
- Source code is licensed under Apache-2.0.

Third-party material must retain its original license and attribution and must
be documented in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) when it is
distributed with this project. The `MetaX-KernelWiki` submodule keeps its own
MIT license and is not relicensed by this repository.

This project uses the Developer Certificate of Origin (DCO), not a Contributor
License Agreement (CLA).

## Signing Off Your Work

All contributors must sign off each commit. The sign-off certifies that the
contribution is your original work, that you have the right to submit it under
the applicable open-source license, or that another person who made the same
certification provided it to you.

Use the `--signoff` or `-s` option when creating commits:

```bash
git commit -s -m "Add cool feature."
```

This appends a line like the following to the commit message:

```text
Signed-off-by: Your Name <your@email.com>
```

Contributions containing commits without a valid sign-off will not be accepted.

## Developer Certificate of Origin 1.1

```text
Developer Certificate of Origin
Version 1.1

Copyright (C) 2004, 2006 The Linux Foundation and its contributors.

Everyone is permitted to copy and distribute verbatim copies of this
license document, but changing it is not allowed.

Developer's Certificate of Origin 1.1

By making a contribution to this project, I certify that:

(a) The contribution was created in whole or in part by me and I
    have the right to submit it under the open source license
    indicated in the file; or

(b) The contribution is based upon previous work that, to the best
    of my knowledge, is covered under an appropriate open source
    license and I have the right under that license to submit that
    work with modifications, whether created in whole or in part
    by me, under the same open source license (unless I am
    permitted to submit under a different license), as indicated
    in the file; or

(c) The contribution was provided directly to me by some other
    person who certified (a), (b) or (c) and I have not modified
    it.

(d) I understand and agree that this project and the contribution
    are public and that a record of the contribution (including all
    personal information I submit with it, including my sign-off) is
    maintained indefinitely and may be redistributed consistent with
    this project or the open source license(s) involved.
```

The canonical DCO text is available at [developercertificate.org](https://developercertificate.org/).
