// Minimal MetaX validation runner for the KDA v8 observation/gate experiment.
// One operator (out = a * in), a SIMT scalar baseline and a float4 candidate,
// with correctness and ABBA benchmark modes. It is a harness experiment, not
// an operator submission: the measured workload is real device work so the
// XCORE clock handshake and the frozen window floor are exercised.
#include <cuda_runtime.h>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <string>
#include <vector>

#include <unistd.h>

#define CUDA_CHECK(call)                                                     \
    do {                                                                     \
        cudaError_t err_ = (call);                                           \
        if (err_ != cudaSuccess) {                                           \
            std::fprintf(stderr, "%s:%d: %s -> error %d\n", __FILE__,        \
                         __LINE__, #call, static_cast<int>(err_));           \
            return 2;                                                        \
        }                                                                    \
    } while (0)

static const long kN = 16L * 1024 * 1024;  // 64 MiB per buffer
static const float kScale = 1.25f;
static const int kThreads = 256;

__global__ void scale_scalar(const float *__restrict__ in,
                             float *__restrict__ out, float a, long n) {
    long i = (long)blockIdx.x * blockDim.x + threadIdx.x;
    long stride = (long)gridDim.x * blockDim.x;
    for (; i < n; i += stride) out[i] = a * in[i];
}

__global__ void scale_vec4(const float4 *__restrict__ in,
                           float4 *__restrict__ out, float a, long n4) {
    long i = (long)blockIdx.x * blockDim.x + threadIdx.x;
    long stride = (long)gridDim.x * blockDim.x;
    for (; i < n4; i += stride) {
        float4 v = in[i];
        v.x *= a;
        v.y *= a;
        v.z *= a;
        v.w *= a;
        out[i] = v;
    }
}

static bool exists(const std::string &path) {
    return access(path.c_str(), F_OK) == 0;
}

static void touch(const std::string &path) {
    FILE *f = std::fopen(path.c_str(), "w");
    if (f) std::fclose(f);
}

static double now_s() {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

static double median(std::vector<double> values) {
    if (values.empty()) return 0.0;
    std::sort(values.begin(), values.end());
    size_t mid = values.size() / 2;
    if (values.size() % 2) return values[mid];
    return 0.5 * (values[mid - 1] + values[mid]);
}

static double read_clock_mhz(const std::string &path) {
    FILE *f = std::fopen(path.c_str(), "r");
    if (!f) return -1.0;
    std::string text;
    char buffer[4096];
    size_t got;
    while ((got = std::fread(buffer, 1, sizeof(buffer), f)) > 0)
        text.append(buffer, got);
    std::fclose(f);
    size_t selected = text.find("\"selected_device\"");
    if (selected == std::string::npos) return -1.0;
    size_t key = text.find("\"xcore_mhz\"", selected);
    if (key == std::string::npos) return -1.0;
    size_t colon = text.find(':', key);
    if (colon == std::string::npos) return -1.0;
    return std::atof(text.c_str() + colon + 1);
}

static const char *arg_value(int argc, char **argv, const char *name,
                             const char *fallback) {
    for (int i = 1; i + 1 < argc; ++i)
        if (std::strcmp(argv[i], name) == 0) return argv[i + 1];
    return fallback;
}

static double arg_double(int argc, char **argv, const char *name,
                         double fallback) {
    const char *value = arg_value(argc, argv, name, nullptr);
    return value ? std::atof(value) : fallback;
}

static int arg_int(int argc, char **argv, const char *name, int fallback) {
    const char *value = arg_value(argc, argv, name, nullptr);
    return value ? std::atoi(value) : fallback;
}

struct Identity {
    std::string run_id;
    std::string candidate_id;
    std::string source_sha;
    std::string binary_sha;
    std::string correctness_run;
    std::string visibility;
    std::string pci;
};

static Identity identity_from_args(int argc, char **argv) {
    Identity id;
    id.run_id = arg_value(argc, argv, "--run-id", "");
    id.candidate_id = arg_value(argc, argv, "--candidate-id", "");
    id.source_sha = arg_value(argc, argv, "--source-sha", "");
    id.binary_sha = arg_value(argc, argv, "--binary-sha", "");
    id.correctness_run = arg_value(argc, argv, "--correctness-run",
                                   id.run_id.c_str());
    id.visibility = arg_value(argc, argv, "--visibility", "unset");
    id.pci = arg_value(argc, argv, "--pci", "");
    return id;
}

static void write_identity_fields(FILE *f, const Identity &id) {
    std::fprintf(f, "  \"run_id\": \"%s\",\n", id.run_id.c_str());
    std::fprintf(f, "  \"candidate_id\": \"%s\",\n", id.candidate_id.c_str());
    std::fprintf(f, "  \"source_sha256\": \"%s\",\n", id.source_sha.c_str());
    std::fprintf(f, "  \"binary_sha256\": \"%s\",\n", id.binary_sha.c_str());
    std::fprintf(f, "  \"correctness_run\": \"%s\",\n",
                 id.correctness_run.c_str());
    std::fprintf(f, "  \"correctness_binary_sha256\": \"%s\",\n",
                 id.binary_sha.c_str());
    std::fprintf(f,
                 "  \"device\": {\"visibility\": \"%s\", \"pci_bus_id\": "
                 "\"%s\"},\n",
                 id.visibility.c_str(), id.pci.c_str());
}

static int run_check(int argc, char **argv) {
    Identity id = identity_from_args(argc, argv);
    const char *out_path = arg_value(argc, argv, "--out", "");
    const double atol = arg_double(argc, argv, "--atol", 1e-5);
    const double rtol = arg_double(argc, argv, "--rtol", 1e-5);
    if (id.run_id.empty() || id.candidate_id.empty() || !out_path) {
        std::fprintf(stderr, "check: missing --run-id/--candidate-id/--out\n");
        return 1;
    }

    std::vector<float> host_in(kN), host_ref(kN), host_cand(kN);
    for (long i = 0; i < kN; ++i)
        host_in[i] = static_cast<float>((i % 1021) - 510) / 128.0f;
    for (long i = 0; i < kN; ++i) host_ref[i] = kScale * host_in[i];

    float *dev_in = nullptr, *dev_cand = nullptr;
    CUDA_CHECK(cudaMalloc(&dev_in, kN * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&dev_cand, kN * sizeof(float)));
    CUDA_CHECK(cudaMemcpy(dev_in, host_in.data(), kN * sizeof(float),
                          cudaMemcpyHostToDevice));

    int blocks = 4096;
    scale_vec4<<<blocks, kThreads>>>(
        reinterpret_cast<const float4 *>(dev_in),
        reinterpret_cast<float4 *>(dev_cand), kScale, kN / 4);
    CUDA_CHECK(cudaDeviceSynchronize());
    CUDA_CHECK(cudaMemcpy(host_cand.data(), dev_cand, kN * sizeof(float),
                          cudaMemcpyDeviceToHost));

    double max_abs = 0.0, max_rel = 0.0, sumsq = 0.0, dot = 0.0, na = 0.0,
           nb = 0.0;
    long non_finite = 0;
    double margin = 0.0;
    for (long i = 0; i < kN; ++i) {
        double ref = host_ref[i], got = host_cand[i];
        double diff = std::fabs(got - ref);
        max_abs = std::max(max_abs, diff);
        max_rel = std::max(max_rel, diff / std::max(1e-30, std::fabs(ref)));
        sumsq += diff * diff;
        dot += ref * got;
        na += ref * ref;
        nb += got * got;
        if (!std::isfinite(got)) non_finite += 1;
        margin = std::max(margin, diff / (atol + rtol * std::fabs(ref)));
    }
    double rmse = std::sqrt(sumsq / static_cast<double>(kN));
    double cosine = dot / std::sqrt(std::max(1e-30, na * nb));

    // A discriminating negative: the same kernel with a doubled scale.
    float *dev_neg = nullptr;
    CUDA_CHECK(cudaMalloc(&dev_neg, kN * sizeof(float)));
    scale_vec4<<<blocks, kThreads>>>(
        reinterpret_cast<const float4 *>(dev_in),
        reinterpret_cast<float4 *>(dev_neg), 2.0f * kScale, kN / 4);
    CUDA_CHECK(cudaDeviceSynchronize());
    std::vector<float> host_neg(kN);
    CUDA_CHECK(cudaMemcpy(host_neg.data(), dev_neg, kN * sizeof(float),
                          cudaMemcpyDeviceToHost));
    double neg_max_abs = 0.0;
    for (long i = 0; i < kN; ++i)
        neg_max_abs = std::max(neg_max_abs,
                               std::fabs(static_cast<double>(host_neg[i]) -
                                         host_ref[i]));
    double neg_margin = neg_max_abs / std::max(1e-30, atol);

    // Invariants: input unchanged and a repeated candidate call bit-equal.
    bool input_unchanged = true;
    for (long i = 0; i < kN; ++i)
        if (host_in[i] != static_cast<float>((i % 1021) - 510) / 128.0f)
            input_unchanged = false;
    CUDA_CHECK(cudaMemcpy(dev_cand, host_cand.data(), kN * sizeof(float),
                          cudaMemcpyHostToDevice));
    scale_vec4<<<blocks, kThreads>>>(
        reinterpret_cast<const float4 *>(dev_in),
        reinterpret_cast<float4 *>(dev_cand), kScale, kN / 4);
    CUDA_CHECK(cudaDeviceSynchronize());
    std::vector<float> host_repeat(kN);
    CUDA_CHECK(cudaMemcpy(host_repeat.data(), dev_cand, kN * sizeof(float),
                          cudaMemcpyDeviceToHost));
    bool repeat_equal =
        std::memcmp(host_cand.data(), host_repeat.data(), kN * sizeof(float)) ==
        0;

    bool pass = margin <= 1.0 && non_finite == 0 && neg_margin > 1.0 &&
                input_unchanged && repeat_equal;
    FILE *f = std::fopen(out_path, "w");
    if (!f) {
        std::fprintf(stderr, "check: cannot write %s\n", out_path);
        return 1;
    }
    std::fprintf(f, "{\n");
    write_identity_fields(f, id);
    std::fprintf(f,
                 "  \"tolerance_basis\": \"fp32 scale, atol=1e-5, rtol=1e-5\","
                 "\n");
    std::fprintf(f, "  \"pass\": %s,\n", pass ? "true" : "false");
    std::fprintf(f, "  \"workloads\": [\n    {\"name\": \"main\", "
                    "\"pass\": %s, \"max_abs\": %.17g, \"max_rel\": %.17g, "
                    "\"rmse\": %.17g, \"cosine\": %.17g, "
                    "\"normalized_margin\": %.17g, \"non_finite\": %ld}\n  "
                    "],\n",
                 pass ? "true" : "false", max_abs, max_rel, rmse, cosine,
                 margin, non_finite);
    std::fprintf(f,
                 "  \"negatives\": [{\"name\": \"wrong_scale\", "
                 "\"rejected\": %s, \"evidence\": \"max_abs=%.17g "
                 "margin=%.17g\"}],\n",
                 neg_margin > 1.0 ? "true" : "false", neg_max_abs, neg_margin);
    std::fprintf(f,
                 "  \"invariants\": [{\"name\": \"inputs_unchanged\", "
                 "\"pass\": %s}, {\"name\": \"repeat_calls_bit_equal\", "
                 "\"pass\": %s}]\n}\n",
                 input_unchanged ? "true" : "false",
                 repeat_equal ? "true" : "false");
    std::fclose(f);
    std::printf("check %s: pass=%d margin=%.6g neg_margin=%.6g\n",
                id.run_id.c_str(), pass, margin, neg_margin);

    cudaFree(dev_in);
    cudaFree(dev_cand);
    cudaFree(dev_neg);
    return pass ? 0 : 3;
}

static int run_bench(int argc, char **argv) {
    Identity id = identity_from_args(argc, argv);
    const char *out_path = arg_value(argc, argv, "--out", "");
    const char *before_clock = arg_value(argc, argv, "--clock-before", "");
    const char *after_clock = arg_value(argc, argv, "--clock-after", "");
    const char *marker_dir = arg_value(argc, argv, "--marker-dir", ".");
    const int burst = arg_int(argc, argv, "--burst", 64);
    const int groups = arg_int(argc, argv, "--groups", 8);
    const double warmup_s = arg_double(argc, argv, "--warmup-s", 1.5);
    const double aa_threshold = arg_double(argc, argv, "--aa-threshold", 3.0);
    const double floor_ms = arg_double(argc, argv, "--window-floor-ms", 2.0);
    if (id.run_id.empty() || id.candidate_id.empty() || !out_path ||
        !*before_clock || !*after_clock) {
        std::fprintf(stderr, "bench: missing required arguments\n");
        return 1;
    }

    float *dev_in = nullptr, *dev_base = nullptr, *dev_cand = nullptr;
    CUDA_CHECK(cudaMalloc(&dev_in, kN * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&dev_base, kN * sizeof(float)));
    CUDA_CHECK(cudaMalloc(&dev_cand, kN * sizeof(float)));
    std::vector<float> host_in(kN);
    for (long i = 0; i < kN; ++i)
        host_in[i] = static_cast<float>((i % 1021) - 510) / 128.0f;
    CUDA_CHECK(cudaMemcpy(dev_in, host_in.data(), kN * sizeof(float),
                          cudaMemcpyHostToDevice));

    const int blocks = 4096;
    auto launch = [&](bool candidate) {
        if (candidate) {
            scale_vec4<<<blocks, kThreads>>>(
                reinterpret_cast<const float4 *>(dev_in),
                reinterpret_cast<float4 *>(dev_cand), kScale, kN / 4);
        } else {
            scale_scalar<<<blocks, kThreads>>>(dev_in, dev_base, kScale, kN);
        }
    };
    auto launch_burst = [&](bool candidate, int count) {
        for (int i = 0; i < count; ++i) launch(candidate);
    };

    cudaEvent_t start, stop;
    CUDA_CHECK(cudaEventCreate(&start));
    CUDA_CHECK(cudaEventCreate(&stop));

    auto window_ms = [&](bool candidate, int count) -> double {
        launch(candidate);  // untimed wake launch
        CUDA_CHECK(cudaDeviceSynchronize());
        CUDA_CHECK(cudaEventRecord(start));
        launch_burst(candidate, count);
        CUDA_CHECK(cudaEventRecord(stop));
        CUDA_CHECK(cudaEventSynchronize(stop));
        float ms = 0.0f;
        CUDA_CHECK(cudaEventElapsedTime(&ms, start, stop));
        return static_cast<double>(ms);
    };

    // Warm up with the measured workload, bounded by device time.
    double warmed = 0.0;
    while (warmed < warmup_s * 1000.0) {
        warmed += window_ms(true, 16);
    }

    const std::string ready_before = std::string(marker_dir) + "/clock_before.ready";
    const std::string go_before = std::string(marker_dir) + "/clock_before.go";
    const std::string ready_after = std::string(marker_dir) + "/clock_after.ready";
    const std::string go_after = std::string(marker_dir) + "/clock_after.go";
    std::remove(ready_before.c_str());
    std::remove(ready_after.c_str());

    auto keep_warm_until = [&](const std::string &go, const char *label) {
        double started = now_s();
        while (!exists(go)) {
            if (now_s() - started > 30.0) {
                std::fprintf(stderr, "bench: timeout waiting for %s\n", label);
                std::exit(4);
            }
            launch_burst(true, 8);
            if (cudaDeviceSynchronize() != cudaSuccess) std::exit(2);
        }
    };

    touch(ready_before);
    keep_warm_until(go_before, "clock_before.go");
    double clock_before = read_clock_mhz(before_clock);

    std::vector<double> base_windows, cand_windows, base_samples, cand_samples;
    std::vector<double> aa_base, aa_cand;
    for (int g = 0; g < groups; ++g) {
        double b1 = window_ms(false, burst) / burst;
        double c1 = window_ms(true, burst) / burst;
        double c2 = window_ms(true, burst) / burst;
        double b2 = window_ms(false, burst) / burst;
        base_windows.push_back(b1 * burst);
        base_windows.push_back(b2 * burst);
        cand_windows.push_back(c1 * burst);
        cand_windows.push_back(c2 * burst);
        base_samples.push_back(b1);
        base_samples.push_back(b2);
        cand_samples.push_back(c1);
        cand_samples.push_back(c2);
        aa_base.push_back(std::fabs(b1 - b2) / std::max(b1, b2) * 100.0);
        aa_cand.push_back(std::fabs(c1 - c2) / std::max(c1, c2) * 100.0);
    }

    touch(ready_after);
    keep_warm_until(go_after, "clock_after.go");
    double clock_after = read_clock_mhz(after_clock);

    double cand_median = median(cand_samples);
    double base_median = median(base_samples);
    double aa_measured = std::max(median(aa_base), median(aa_cand));
    int cand_min = static_cast<int>(std::ceil(floor_ms / cand_median));
    int base_min = static_cast<int>(std::ceil(floor_ms / base_median));
    int min_burst = std::max(cand_min, base_min);
    double speedup = base_median / cand_median;
    double base_min_ms = *std::min_element(base_samples.begin(), base_samples.end());
    double base_max_ms = *std::max_element(base_samples.begin(), base_samples.end());
    double cand_min_ms = *std::min_element(cand_samples.begin(), cand_samples.end());
    double cand_max_ms = *std::max_element(cand_samples.begin(), cand_samples.end());

    FILE *f = std::fopen(out_path, "w");
    if (!f) {
        std::fprintf(stderr, "bench: cannot write %s\n", out_path);
        return 1;
    }
    std::fprintf(f, "{\n");
    write_identity_fields(f, id);
    std::fprintf(f, "  \"unit\": \"ms\",\n");
    std::fprintf(f, "  \"baseline_class\": \"simt-reference\",\n");
    std::fprintf(f,
                 "  \"comparison\": \"same source/build/binary/environment/"
                 "workload\",\n");
    std::fprintf(f, "  \"workloads\": [\n    {\n");
    std::fprintf(f, "      \"name\": \"main\",\n");
    std::fprintf(f, "      \"median_ms\": %.17g,\n", cand_median);
    std::fprintf(f, "      \"min_ms\": %.17g,\n", cand_min_ms);
    std::fprintf(f, "      \"max_ms\": %.17g,\n", cand_max_ms);
    std::fprintf(f, "      \"samples\": [");
    for (size_t i = 0; i < cand_samples.size(); ++i)
        std::fprintf(f, "%s%.17g", i ? ", " : "", cand_samples[i]);
    std::fprintf(f, "],\n      \"window_ms\": [");
    for (size_t i = 0; i < cand_windows.size(); ++i)
        std::fprintf(f, "%s%.17g", i ? ", " : "", cand_windows[i]);
    std::fprintf(f, "],\n");
    std::fprintf(f, "      \"baseline_median_ms\": %.17g,\n", base_median);
    std::fprintf(f, "      \"baseline_min_ms\": %.17g,\n", base_min_ms);
    std::fprintf(f, "      \"baseline_max_ms\": %.17g,\n", base_max_ms);
    std::fprintf(f, "      \"baseline_samples\": [");
    for (size_t i = 0; i < base_samples.size(); ++i)
        std::fprintf(f, "%s%.17g", i ? ", " : "", base_samples[i]);
    std::fprintf(f, "],\n      \"baseline_window_ms\": [");
    for (size_t i = 0; i < base_windows.size(); ++i)
        std::fprintf(f, "%s%.17g", i ? ", " : "", base_windows[i]);
    std::fprintf(f, "],\n");
    std::fprintf(f, "      \"aa_measured_pct\": %.17g,\n", aa_measured);
    std::fprintf(f, "      \"aa_threshold_pct\": %.17g,\n", aa_threshold);
    std::fprintf(f, "      \"speedup\": %.17g,\n", speedup);
    std::fprintf(f, "      \"burst\": %d,\n", burst);
    std::fprintf(f, "      \"burst_candidate_min\": %d,\n", cand_min);
    std::fprintf(f, "      \"burst_baseline_min\": %d,\n", base_min);
    std::fprintf(f,
                 "      \"kernel_launches_per_call\": {\"candidate\": 1, "
                 "\"baseline\": 1},\n");
    std::fprintf(f, "      \"clock_before_mhz\": %.17g,\n", clock_before);
    std::fprintf(f, "      \"clock_after_mhz\": %.17g\n", clock_after);
    std::fprintf(f, "    }\n  ]\n}\n");
    std::fclose(f);

    std::printf(
        "bench %s: burst=%d cand=%.6f ms base=%.6f ms speedup=%.4f "
        "aa=%.4f%% minima=%d/%d min_windows=%.4f/%.4f clocks=%.0f/%.0f\n",
        id.run_id.c_str(), burst, cand_median, base_median, speedup,
        aa_measured, cand_min, base_min,
        *std::min_element(cand_windows.begin(), cand_windows.end()),
        *std::min_element(base_windows.begin(), base_windows.end()),
        clock_before, clock_after);
    std::printf("bench: shared burst minimum to reach %.2f ms = %d\n",
                floor_ms, min_burst);

    cudaFree(dev_in);
    cudaFree(dev_base);
    cudaFree(dev_cand);
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 2) {
        std::fprintf(stderr, "usage: runner check|bench [options]\n");
        return 1;
    }
    if (std::strcmp(argv[1], "check") == 0) return run_check(argc, argv);
    if (std::strcmp(argv[1], "bench") == 0) return run_bench(argc, argv);
    std::fprintf(stderr, "unknown mode: %s\n", argv[1]);
    return 1;
}
