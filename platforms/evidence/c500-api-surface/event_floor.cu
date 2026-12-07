#include <cstdio>
#include <algorithm>
#include <vector>
#include <cuda_runtime.h>
__global__ void empty_kernel() {}
int main() {
    cudaEvent_t a, b;
    cudaEventCreate(&a); cudaEventCreate(&b);
    // warmup
    for (int i = 0; i < 20; ++i) empty_kernel<<<1, 64>>>();
    cudaDeviceSynchronize();
    std::vector<float> single;
    for (int i = 0; i < 50; ++i) {
        cudaEventRecord(a);
        empty_kernel<<<1, 64>>>();
        cudaEventRecord(b);
        cudaEventSynchronize(b);
        float ms = 0; cudaEventElapsedTime(&ms, a, b);
        single.push_back(ms * 1000.0f);
    }
    std::sort(single.begin(), single.end());
    // burst of 100
    std::vector<float> burst;
    for (int i = 0; i < 10; ++i) {
        cudaEventRecord(a);
        for (int j = 0; j < 100; ++j) empty_kernel<<<1, 64>>>();
        cudaEventRecord(b);
        cudaEventSynchronize(b);
        float ms = 0; cudaEventElapsedTime(&ms, a, b);
        burst.push_back(ms * 1000.0f / 100.0f);
    }
    std::sort(burst.begin(), burst.end());
    printf("single_us median=%.3f min=%.3f max=%.3f\n", single[25], single.front(), single.back());
    printf("burst100_per_launch_us median=%.3f min=%.3f max=%.3f\n", burst[5], burst.front(), burst.back());
    return 0;
}
