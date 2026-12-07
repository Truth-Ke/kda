# v14 Wiki handoff issues

These entries were produced by the v14 campaign handoff. They are feedback
only; the Wiki was not modified. The shared record is
`../round-kda-v8-ab/WIKI_ISSUES.md`.

### 23. mctlass template / v14 handoff — the family query does not surface the operator template

- **Query:** `scripts/query.py --json --limit 10 "mcTlass dense GEMM template C500 bf16"`.
- **Returned:** `wiki/api/mctlass-example-dense-gemm.md` (131),
  `wiki/kernels/dense-gemm.md` (97),
  `wiki/api/mctlass-gemm-kernel-catalog.md` (86); the expected
  `wiki/templates/operator-template-mctlass-dense-gemm.md` was rank 6, outside
  the top 5.
- **Expected:** the operator-template page in the top 5 of a family query.
- **Actual:** the API example and kernel ledger pages rank above the template.
- **Impact:** medium: a new task may start from an API example instead of the
  pinned, validated template.
- **Evidence:** `campaign-v14/query-regression.jsonl` (row 1).
- **Suggested Wiki addition:** boost the operator-template page for its
  family query or cross-link it from the API example.

### 24. softmax / v14 handoff — no softmax operator page

- **Query:** `scripts/query.py --json --limit 10 "masked softmax fp32 C500"`.
- **Returned:** `wiki/api/mctlass-ex-masked-grouped-gemm.md` (42),
  `wiki/kernels/grouped-gemm.md` (40), and other GEMM/MoE pages; no
  `wiki/kernels/softmax.md` exists.
- **Expected:** a softmax kernel/technique page for the C500 masked fp32
  family.
- **Actual:** the query is dominated by masked-GEMM pages; the softmax family
  has no page.
- **Impact:** medium: the prior softmax fixture had to derive semantics from
  `task.yaml` and reduction technique pages; the query regression cannot
  validate a softmax page.
- **Evidence:** `campaign-v14/query-regression.jsonl` (row 3).
- **Suggested Wiki addition:** a masked-softmax operator page with the
  row-reduction contract and C500 result.

### 25. mcflashinfer / v14 handoff — generic query ranks the kernel page above the template

- **Query:** `scripts/query.py --json --limit 10 "paged batch decode attention McFlashInfer C500"`.
- **Returned:** `wiki/kernels/paged-attention.md` (95) then
  `wiki/templates/operator-template-mcflashinfer-batch-decode.md` (rank 2);
  the template-specific query `"McFlashInfer batch decode template"` returns
  the template at rank 1.
- **Expected:** the pinned template visible for the generic unseen-family
  query.
- **Actual:** the kernel page is first; the template is second.
- **Impact:** low: the template is still in the top 3 and the specific query
  finds it; an agent using only the generic query may stop at the kernel page.
- **Evidence:** `campaign-v14/query-regression.jsonl` (rows 4-5).
- **Suggested Wiki addition:** cross-link the template from the paged-attention
  kernel page.
