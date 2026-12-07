# RSI v20 Wiki issues (outside the Wiki)

Appended by campaign `rsi-v20-continuous` (KDA v20). No Wiki page, schema or
index was edited. The query regression is `campaign-v20/query-regression.jsonl`.

## flashattn-layer-norm: wrong top-3

- query: `flashattn layer norm forward`
- returned: ['api-mctlass-ex-hc-prenorm-gemm', 'kernel-rmsnorm', 'api-mctlass-cute-layer']
- expected: ['kernel-layer-norm', 'repo-flashattn-readme']
- actual: wrong (top-3 page ids above)
- impact: the family task used the pinned repository source; the Wiki did not
  route the agent to a layer-norm family page.
- evidence: campaign-v20/query-regression.jsonl, `query.py 'flashattn layer norm forward' --chip c500 --limit 10 --json`

## mcflashinfer-block-sparse-offsets: miss

- query: `block sparse attention offsets`
- returned: ['api-mctlass-threadblock-mma', 'api-mctlass-threadblock-catalog', 'kernel-flashmla']
- expected: ['kernel-block-sparse', 'repo-mcflashinfer-readme']
- actual: miss (no expected page in the top ten)
- impact: the family task used the pinned repository source; the Wiki did not
  route the agent to a block-sparse family page.
- evidence: campaign-v20/query-regression.jsonl, `query.py 'block sparse attention offsets' --chip c500 --limit 10 --json`

## mctlass: wrong top-3

- query: `mctlass dense gemm`
- returned: ['api-mctlass-example-dense-gemm', 'api-mctlass-ex-scaled-gemm', 'api-mctlass-device-gemm']
- expected: ['kernel-dense-gemm']
- actual: wrong (top-3 page ids above)
- impact: the family task used the pinned repository/template source; the Wiki
  did not route the agent to the dense-GEMM family page.
- evidence: campaign-v20/query-regression.jsonl, `query.py 'mctlass dense gemm' --chip c500 --limit 10 --json`

## build-guard: miss

- query: `cucc concurrent compiler build reproducibility`
- returned: ['hw-compiler-targets', 'lang-mxcc', 'doc-metax-mxmaca-language-compiler']
- expected: ['pattern-build-reproducibility', 'repo-maca-toolchain']
- actual: miss (no expected page in the top ten)
- impact: the build-guard mechanism and the v20 mctlass non-determinism are
  not queryable as a pattern; the agent had to record the finding from the
  guard evidence.
- evidence: campaign-v20/query-regression.jsonl, `query.py 'cucc concurrent compiler build reproducibility' --chip c500 --limit 10 --json`

## campaign-evidence: miss

- query: `campaign evidence stage log freeze provenance`
- returned: ['api-mctlass-epilogue', 'api-mctlass-multistage', 'api-mctlass-threadblock-catalog']
- expected: ['pattern-campaign-evidence', 'pattern-build-reproducibility']
- actual: miss (no expected page in the top ten)
- impact: KDA's live campaign-directory self-check and freeze tool-content
  binding have no Wiki page; the v20 change is recorded only in the repository
  and the campaign evidence.
- evidence: campaign-v20/query-regression.jsonl, `query.py 'campaign evidence stage log freeze provenance' --chip c500 --limit 10 --json`
