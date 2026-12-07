# RSI v18 Wiki issues

## flashattn-layer-norm: flashattn layer norm forward

- exact query: `query.py 'flashattn layer norm forward' --chip c500 --limit 10 --json`
- returned page ids: ['api-mctlass-ex-hc-prenorm-gemm', 'kernel-rmsnorm', 'api-mctlass-cute-layer', 'kernel-flash-attention', 'commit-tileops-metax-987134ed35cf', 'repo-vllm-metax-hc-prenorm', 'kernel-activation', 'kernel-kv-cache', 'repo-flashattn-readme', 'kernel-dense-gemm']
- expected page ids: ['kernel-layer-norm', 'repo-flashattn-readme']
- actual top 3: ['api-mctlass-ex-hc-prenorm-gemm', 'kernel-rmsnorm', 'api-mctlass-cute-layer']
- status: wrong
- impact: the new unseen family is the flashattn layer-norm forward; a layer-norm kernel page or the flashattn repo page should rank
- evidence: query.py 'flashattn layer norm forward' --chip c500 --limit 10 --json

## mcflashinfer-block-sparse-offsets: block sparse attention index offsets

- exact query: `query.py 'block sparse attention index offsets' --chip c500 --limit 10 --json`
- returned page ids: ['api-mctlass-threadblock-mma', 'api-mctlass-threadblock-catalog', 'kernel-flashmla', 'kernel-paged-attention', 'kernel-flash-attention', 'pattern-int-overflow', 'kernel-kv-cache', 'kernel-linear-attention', 'api-mctlass-gemm-kernel-catalog', 'commit-tileops-metax-3d34a1b95d78']
- expected page ids: ['pattern-int-overflow', 'kernel-paged-attention']
- actual top 3: ['api-mctlass-threadblock-mma', 'api-mctlass-threadblock-catalog', 'kernel-flashmla']
- status: wrong
- impact: the measured regression family computes int32 offset vectors; the offset-overflow pattern or paged contract should rank
- evidence: query.py 'block sparse attention index offsets' --chip c500 --limit 10 --json

## mctlass: mctlass dense gemm bf16

- exact query: `query.py 'mctlass dense gemm bf16' --chip c500 --limit 10 --json`
- returned page ids: ['api-mctlass-example-dense-gemm', 'kernel-dense-gemm', 'api-mctlass-ex-scaled-gemm', 'api-mctlass-ex-contiguous-grouped-gemm', 'api-mctlass-ex-hc-prenorm-gemm', 'api-mctlass-gemm-kernel-catalog', 'api-mctlass-default-gemm', 'api-mctlass-device-gemm', 'api-mctlass-ex-fused-moe', 'template-mctlass-dense-gemm']
- expected page ids: ['template-mctlass-dense-gemm', 'kernel-dense-gemm']
- actual top 3: ['api-mctlass-example-dense-gemm', 'kernel-dense-gemm', 'api-mctlass-ex-scaled-gemm']
- status: wrong
- impact: known measured family; template and kernel page should rank near the top
- evidence: query.py 'mctlass dense gemm bf16' --chip c500 --limit 10 --json

## softmax: softmax bf16

- exact query: `query.py 'softmax bf16' --chip c500 --limit 10 --json`
- returned page ids: ['kernel-dense-gemm', 'api-mctlass-example-dense-gemm', 'kernel-flash-attention', 'doc-mcoplib-dsv3-dense-gemms', 'kernel-moe', 'api-mctlass-epilogue', 'api-mctlass-threadblock-catalog', 'api-mctlass-threadblock-mma', 'api-mctlass-gemm-kernel-catalog', 'api-mctlass-warp-policy-catalog']
- expected page ids: ['kernel-softmax']
- actual top 3: ['kernel-dense-gemm', 'api-mctlass-example-dense-gemm', 'kernel-flash-attention']
- status: miss
- impact: cross-family query used by the earlier regression
- evidence: query.py 'softmax bf16' --chip c500 --limit 10 --json
