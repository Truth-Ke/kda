# Third-Party Notices

This repository is a fork of [NVlabs/kda](https://github.com/NVlabs/kda) at
`acdd79343c5e9d0c7cb96289f26fd3f1051ce785`. The inherited first-party code and
documentation remain under the upstream mixed license recorded in
[LICENSE](LICENSE): Apache-2.0 for source code, CC-BY-4.0 for
documentation/skills, with the original NVIDIA copyright notices retained.

The NVIDIA-only submodules (`KernelWiki`, `ncu-report-skill`), the CuTe
Hugging Face export tooling and the NVIDIA artifact bundles they carried are
not distributed by this fork. The corresponding license copies were removed
from `third_party_licenses/`.

## Included Git Submodule

### MetaX-KernelWiki

- Path: `skills/MetaX-KernelWiki`
- Source: <https://github.com/Truth-Ke/MetaX-KernelWiki.git>
- Distributed revision: the gitlink recorded at `skills/MetaX-KernelWiki`
  (validated at `7bf61107888bad90fc82e8daa62f4a10b3099cc8`)
- License: MIT, Copyright (c) 2026 MetaX KernelWiki contributors
- License and notices: `skills/MetaX-KernelWiki/LICENSE` and
  `skills/MetaX-KernelWiki/NOTICE` inside the submodule

The submodule's content is not covered by this repository's license. It may
reference or quote third-party kernel sources; those references remain subject
to their upstream terms and are recorded inside the submodule.

## Not Bundled

No NVIDIA CUTLASS, FlashInfer, SGLang, vLLM, DeepGEMM or NVIDIA KernelWiki
material is distributed by this repository. Tasks that use external
repositories record the upstream source and license in their own workspace.
