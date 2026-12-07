#include <cuda_runtime.h>
__global__ void __launch_bounds__(128, 2) k(float* x) { x[threadIdx.x] = 1.0f; }
int main() { return 0; }
