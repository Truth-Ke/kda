# RSI v21 Wiki issues (outside the Wiki)

Appended by campaign `rsi-v21-continuous` (KDA v21). No Wiki page, schema or
index was edited. The query regression is `campaign-v21/query-regression.jsonl`
and includes the new TileLang-Metax top-k family.

## mctlass: wrong top-3

- query: `mctlass dense gemm`
- returned: ['api-mctlass-example-dense-gemm', 'api-mctlass-ex-scaled-gemm', 'api-mctlass-device-gemm']
- expected: ['kernel-dense-gemm']
- actual: `kernel-dense-gemm` is returned at rank 10, outside the top three
- impact: the family task used the pinned repository/template source; the Wiki
  did not route the agent to the dense-GEMM family page in the top three.
- evidence: campaign-v21/query-regression.jsonl, `query.py 'mctlass dense gemm' --chip c500 --limit 10 --json`

## flashattn-layer-norm: wrong top-3

- query: `flashattn layer norm forward`
- returned: ['api-mctlass-ex-hc-prenorm-gemm', 'kernel-rmsnorm', 'api-mctlass-cute-layer']
- expected: ['kernel-layer-norm', 'repo-flashattn-readme']
- actual: `repo-flashattn-readme` is returned at rank 9; no `kernel-layer-norm` page is returned
- impact: the family task used the pinned repository source; the Wiki did not
  route the agent to a layer-norm family page.
- evidence: campaign-v21/query-regression.jsonl, `query.py 'flashattn layer norm forward' --chip c500 --limit 10 --json`

## mcflashinfer-block-sparse-offsets: miss

- query: `block sparse attention offsets`
- returned: ['api-mctlass-threadblock-mma', 'api-mctlass-threadblock-catalog', 'kernel-flashmla']
- expected: ['kernel-block-sparse']
- actual: miss (no expected page in the top ten)
- impact: the family task used the pinned repository source; the Wiki did not
  route the agent to a block-sparse family page.
- evidence: campaign-v21/query-regression.jsonl, `query.py 'block sparse attention offsets' --chip c500 --limit 10 --json`

## build determinism: miss

- query: `cucc build determinism reproducibility`
- returned: ['doc-mcoplib-build-summary', 'repo-op-optimization-tilelang-build', 'doc-mcoplib-code-structure']
- expected: ['pattern-build-reproducibility', 'repo-maca-toolchain']
- actual: miss (no build-reproducibility or toolchain page in the top ten)
- impact: the v21 toolchain probe and the v20 mctlass non-determinism finding
  have no Wiki page; the mechanism candidates are in `wiki_candidates.jsonl`.
- evidence: campaign-v21/query-regression.jsonl, `query.py 'cucc build determinism reproducibility' --chip c500 --limit 10 --json`

## TileLang-Metax top-k: the migration page ranks below the top three

- query: `tilelang topk top-k selection kernel`
- returned: ['kernel-sampling', 'kernel-moe', 'api-mctlass-gemm-kernel-catalog']
- expected: ['kernel-sampling', 'migration-tilelang-cuda-to-maca']
- actual: `kernel-sampling` ranks first (good), but the TileLang migration page
  is rank 6; no TileLang top-k implementation page exists.
- impact: the new unseen family found the generic sampling page; the
  TileLang-specific migration knowledge is not surfaced for a top-k query.
- evidence: campaign-v21/query-regression.jsonl, `query.py 'tilelang topk top-k selection kernel' --chip c500 --limit 10 --json`
