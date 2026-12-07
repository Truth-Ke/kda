# RSI v19 Wiki issues (outside the Wiki)

Appended by campaign `rsi-v19-continuous` (KDA v19). No Wiki page, schema or
index was edited.

## flashattn-layer-norm: wrong top-3

- query: `flashattn layer norm forward`
- returned: ['api-mctlass-ex-hc-prenorm-gemm', 'kernel-rmsnorm', 'api-mctlass-cute-layer']
- expected: ['kernel-layer-norm', 'repo-flashattn-readme']
- actual: wrong (top-3 page ids above)
- impact: the family task had to use the pinned repository source directly;
  the Wiki did not route the agent to a family page.
- evidence: campaign-v19/query-regression.jsonl, `query.py 'flashattn layer norm forward' --chip c500 --limit 10 --json`

## mcflashinfer-block-sparse-offsets: wrong top-3

- query: `block sparse attention offsets`
- returned: ['api-mctlass-threadblock-mma', 'api-mctlass-threadblock-catalog', 'kernel-flashmla']
- expected: ['kernel-block-sparse', 'repo-mcflashinfer-readme']
- actual: wrong (top-3 page ids above)
- impact: the family task had to use the pinned repository source directly;
  the Wiki did not route the agent to a family page.
- evidence: campaign-v19/query-regression.jsonl, `query.py 'block sparse attention offsets' --chip c500 --limit 10 --json`

## mctlass: wrong top-3

- query: `mctlass dense gemm`
- returned: ['api-mctlass-example-dense-gemm', 'api-mctlass-ex-scaled-gemm', 'api-mctlass-device-gemm']
- expected: ['kernel-dense-gemm']
- actual: wrong (top-3 page ids above)
- impact: the family task had to use the pinned repository source directly;
  the Wiki did not route the agent to a family page.
- evidence: campaign-v19/query-regression.jsonl, `query.py 'mctlass dense gemm' --chip c500 --limit 10 --json`

## build-guard: wrong top-3

- query: `cucc concurrent compiler build reproducibility`
- returned: ['hw-compiler-targets', 'lang-mxcc', 'doc-metax-mxmaca-language-compiler']
- expected: ['pattern-build-reproducibility', 'repo-maca-toolchain']
- actual: wrong (top-3 page ids above)
- impact: the family task had to use the pinned repository source directly;
  the Wiki did not route the agent to a family page.
- evidence: campaign-v19/query-regression.jsonl, `query.py 'cucc concurrent compiler build reproducibility' --chip c500 --limit 10 --json`
