// Probe: which CUDA-compatible headers and symbols work with the validated cucc line.
#include <cstdio>
#include <cuda_runtime.h>
#include <cuda_bf16.h>

__global__ void fill_kernel(__nv_bfloat16* out, float v) {
    out[threadIdx.x] = __float2bfloat16_rn(v + threadIdx.x);
}

int main() {
    int count = 0;
    if (cudaGetDeviceCount(&count) != cudaSuccess || count < 1) {
        printf("FAIL cudaGetDeviceCount count=%d\n", count);
        return 1;
    }
    cudaDeviceProp prop{};
    if (cudaGetDeviceProperties(&prop, 0) != cudaSuccess) {
        printf("FAIL cudaGetDeviceProperties\n");
        return 1;
    }
    __nv_bfloat16* dev = nullptr;
    if (cudaMalloc(&dev, 64 * sizeof(__nv_bfloat16)) != cudaSuccess) {
        printf("FAIL cudaMalloc\n");
        return 1;
    }
    cudaEvent_t a, b;
    cudaEventCreate(&a);
    cudaEventCreate(&b);
    cudaEventRecord(a);
    fill_kernel<<<1, 64>>>(dev, 1.0f);
    cudaEventRecord(b);
    cudaEventSynchronize(b);
    float ms = -1.0f;
    cudaEventElapsedTime(&ms, a, b);
    __nv_bfloat16 host[64];
    cudaMemcpy(host, dev, sizeof(host), cudaMemcpyDeviceToHost);
    float back = __bfloat162float(host[7]);
    printf("OK name=%s pci=0x%x smem=%zu ms=%.6f bf16_7=%.1f\n",
           prop.name, prop.pciBusID, (size_t)prop.sharedMemPerBlock, ms, back);
    cudaFree(dev);
    cudaEventDestroy(a);
    cudaEventDestroy(b);
    return 0;
}
