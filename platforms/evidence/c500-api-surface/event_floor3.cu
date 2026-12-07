#include <cstdio>
#include <algorithm>
#include <vector>
#include <cuda_runtime.h>
int main() {
    cudaEvent_t a, b; cudaEventCreate(&a); cudaEventCreate(&b);
    cudaDeviceSynchronize();
    std::vector<float> v;
    for (int i = 0; i < 50; ++i) {
        cudaEventRecord(a); cudaEventRecord(b);
        cudaEventSynchronize(b);
        float ms = 0; cudaEventElapsedTime(&ms, a, b);
        v.push_back(ms * 1000.0f);
    }
    std::sort(v.begin(), v.end());
    printf("empty_pair_us median=%.3f min=%.3f max=%.3f\n", v[25], v.front(), v.back());
    return 0;
}
