"""Unit tests for the benchmark evidence contract and its CLI wiring.

No GPU is required. The fixture satisfies every check; each test mutates one
field and asserts the contract reports that field, so a regression points at
the rule that broke.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import kda  # noqa: E402
import stage_runner  # noqa: E402
from benchmark_evidence import check_benchmark  # noqa: E402


def make_workload(**overrides) -> dict:
    workload = {
        "name": "main",
        "median_ms": 1.0,
        "min_ms": 0.9,
        "max_ms": 1.1,
        "samples": [1.0, 0.9, 1.1],
        "baseline_median_ms": 2.0,
        "baseline_min_ms": 1.9,
        "baseline_max_ms": 2.1,
        "baseline_samples": [2.0, 1.9, 2.1],
        "speedup": 2.0,
        "aa_measured_pct": 0.5,
        "aa_threshold_pct": 3.0,
        "burst": 64,
        "burst_candidate_min": 32,
        "burst_baseline_min": 64,
        "kernel_launches_per_call": {"candidate": 1, "baseline": 2},
        "window_ms": [64.0, 63.0],
        "baseline_window_ms": [128.0, 127.0],
        "clock_before_mhz": 1125.0,
        "clock_after_mhz": 1125.0,
    }
    workload.update(overrides)
    return workload


def make_benchmark(**overrides) -> dict:
    benchmark = {
        "run_id": "run_001",
        "candidate_id": "candidate_001",
        "unit": "ms",
        "baseline_class": "simt-reference",
        "comparison": "same source/build/binary/environment/workload",
        "source_sha256": "a" * 64,
        "binary_sha256": "b" * 64,
        "correctness_binary_sha256": "b" * 64,
        "correctness_run": "run_001",
        "device": {
            "visibility": "CUDA_VISIBLE_DEVICES=4",
            "pci_bus_id": "0000:32:00.0",
        },
        "workloads": [make_workload()],
    }
    benchmark.update(overrides)
    return benchmark


def make_contract() -> dict:
    return {
        "expected_workloads": ["main"],
        "aa_thresholds_pct": {"main": 3.0},
        "ab_frozen": {
            "abba_groups": 8,
            "burst_target_ms": 2.5,
            "window_floor_ms": 2.0,
        },
    }


class BenchmarkContractTest(unittest.TestCase):
    def test_matching_document_passes(self):
        document = make_benchmark(
            abba_groups=8, burst_target_ms=2.5, window_floor_ms=2.0)
        self.assertEqual(
            check_benchmark(document, window_floor_ms=2.0,
                            task_contract=make_contract()), [])

    def test_missing_frozen_workload_is_reported(self):
        contract = make_contract()
        contract["expected_workloads"] = ["main", "guard"]
        problems = check_benchmark(
            make_benchmark(abba_groups=8, burst_target_ms=2.5,
                           window_floor_ms=2.0),
            window_floor_ms=2.0, task_contract=contract)
        self.assertTrue(any("missing frozen workloads" in p for p in problems))

    def test_group_and_burst_mismatch_are_reported(self):
        document = make_benchmark(
            abba_groups=4, burst_target_ms=1.0, window_floor_ms=2.0)
        problems = check_benchmark(
            document, window_floor_ms=2.0, task_contract=make_contract())
        self.assertTrue(any("abba_groups" in p for p in problems))
        self.assertTrue(any("burst_target_ms" in p for p in problems))

    def test_threshold_and_floor_mismatch_are_reported(self):
        document = make_benchmark(
            abba_groups=8, burst_target_ms=2.5, window_floor_ms=2.0)
        document["workloads"][0]["aa_threshold_pct"] = 5.0
        problems = check_benchmark(
            document, window_floor_ms=2.0, task_contract=make_contract())
        self.assertTrue(any("aa_threshold_pct" in p for p in problems))
        problems = check_benchmark(
            document, window_floor_ms=0.2, task_contract=make_contract())
        self.assertTrue(any("--window-floor-ms" in p for p in problems))


class BenchmarkEvidenceTest(unittest.TestCase):
    def test_valid_document_passes(self):
        self.assertEqual(check_benchmark(make_benchmark()), [])

    def test_sha_prefix_is_accepted(self):
        document = make_benchmark(source_sha256="sha256:" + "a" * 64)
        self.assertEqual(check_benchmark(document), [])

    def test_non_object_is_reported(self):
        self.assertEqual(check_benchmark([]),
                         ["benchmark: expected a JSON object"])

    def test_missing_identity_is_reported(self):
        document = make_benchmark()
        del document["candidate_id"]
        self.assertIn("candidate_id: expected a non-empty string",
                      check_benchmark(document))

    def test_unit_must_be_ms(self):
        problems = check_benchmark(make_benchmark(unit="us"))
        self.assertIn('unit: expected "ms"', problems)

    def test_bad_hash_is_reported(self):
        problems = check_benchmark(make_benchmark(binary_sha256="ABC"))
        self.assertIn(
            "binary_sha256: expected 64 lowercase hex characters", problems)

    def test_benchmark_binary_must_match_correctness_binary(self):
        problems = check_benchmark(
            make_benchmark(correctness_binary_sha256="c" * 64))
        self.assertIn(
            "correctness_binary_sha256: does not match the benchmark binary",
            problems)

    def test_device_provenance_is_required(self):
        problems = check_benchmark(make_benchmark(device={}))
        self.assertIn("device.visibility: expected CUDA_VISIBLE_DEVICES=<n> "
                      "or MACA_VISIBLE_DEVICES=<n>", problems)
        self.assertIn("device.pci_bus_id: expected a non-empty string",
                      problems)

    def test_expected_device_matches_cuda_visibility(self):
        self.assertEqual(check_benchmark(make_benchmark(),
                                         expected_device=4), [])

    def test_expected_device_matches_maca_visibility(self):
        document = make_benchmark()
        document["device"]["visibility"] = "MACA_VISIBLE_DEVICES=5"
        self.assertEqual(check_benchmark(document, expected_device=5), [])

    def test_expected_device_mismatch_fails(self):
        problems = check_benchmark(make_benchmark(), expected_device=5)
        self.assertIn(
            "device.visibility: CUDA_VISIBLE_DEVICES=4 does not match "
            "--device 5", problems)

    def test_expected_device_none_skips_binding(self):
        document = make_benchmark()
        document["device"]["visibility"] = "CUDA_VISIBLE_DEVICES=7"
        self.assertEqual(check_benchmark(document), [])

    def test_expected_device_requires_numeric_visibility(self):
        document = make_benchmark()
        document["device"]["visibility"] = "CUDA_VISIBLE_DEVICES=GPU-abc"
        problems = check_benchmark(document, expected_device=4)
        self.assertTrue(any("cannot bind" in problem
                            for problem in problems))

    def test_workload_order_is_checked(self):
        document = make_benchmark(workloads=[
            make_workload(median_ms=3.0, max_ms=1.1)])
        self.assertIn("workload[main]: min_ms <= median_ms <= max_ms is violated",
                      check_benchmark(document))

    def test_speedup_must_match_the_medians(self):
        problems = check_benchmark(make_benchmark(workloads=[
            make_workload(speedup=3.0)]))
        self.assertIn("workload[main].speedup: 3.0 does not match "
                      "baseline/median", problems)

    def test_aa_above_threshold_fails(self):
        problems = check_benchmark(make_benchmark(workloads=[
            make_workload(aa_measured_pct=3.62, aa_threshold_pct=3.0)]))
        self.assertIn("workload[main]: measured A/A 3.620% exceeds the declared "
                      "3.000%; re-time, do not widen the gate", problems)

    def test_missing_burst_fails(self):
        workload = make_workload()
        del workload["burst"]
        problems = check_benchmark(make_benchmark(workloads=[workload]))
        self.assertIn("workload[main].burst: expected a positive integer "
                      "(one shared timed burst for both arms)", problems)

    def test_missing_candidate_minimum_fails(self):
        workload = make_workload()
        del workload["burst_candidate_min"]
        problems = check_benchmark(make_benchmark(workloads=[workload]))
        self.assertIn(
            "workload[main].burst_candidate_min: required positive integer "
            "(per-arm calibration minimum)", problems)

    def test_missing_baseline_minimum_fails(self):
        workload = make_workload()
        del workload["burst_baseline_min"]
        problems = check_benchmark(make_benchmark(workloads=[workload]))
        self.assertIn(
            "workload[main].burst_baseline_min: required positive integer "
            "(per-arm calibration minimum)", problems)

    def test_both_minima_are_required(self):
        workload = make_workload()
        del workload["burst_candidate_min"]
        del workload["burst_baseline_min"]
        problems = check_benchmark(make_benchmark(workloads=[workload]))
        self.assertIn(
            "workload[main].burst_candidate_min: required positive integer "
            "(per-arm calibration minimum)", problems)
        self.assertIn(
            "workload[main].burst_baseline_min: required positive integer "
            "(per-arm calibration minimum)", problems)

    def test_invalid_minimum_fails(self):
        problems = check_benchmark(make_benchmark(workloads=[
            make_workload(burst_candidate_min="32")]))
        self.assertIn(
            "workload[main].burst_candidate_min: expected a positive integer",
            problems)

    def test_burst_below_minimum_fails(self):
        problems = check_benchmark(make_benchmark(workloads=[
            make_workload(burst=32, burst_candidate_min=64,
                          burst_baseline_min=16)]))
        self.assertIn("workload[main].burst: 32 is below max(per-arm minima) 64",
                      problems)

    def test_burst_at_or_above_minimum_passes(self):
        for burst in (64, 128):
            document = make_benchmark(workloads=[
                make_workload(burst=burst, burst_candidate_min=64,
                              burst_baseline_min=16)])
            self.assertEqual(check_benchmark(document), [])

    def test_invalid_launch_count_is_reported(self):
        problems = check_benchmark(make_benchmark(workloads=[
            make_workload(kernel_launches_per_call={"other": 1})]))
        self.assertIn("workload[main].kernel_launches_per_call: expected a "
                      "positive integer or an object with candidate/baseline "
                      "counts", problems)

    def test_cross_class_clock_fails(self):
        problems = check_benchmark(make_benchmark(workloads=[
            make_workload(clock_before_mhz=685.0)]))
        self.assertIn("workload[main]: timed region did not reach the boost "
                      "class (685.0 -> 1125.0 MHz)", problems)

    def test_clock_spread_fails(self):
        problems = check_benchmark(make_benchmark(workloads=[
            make_workload(clock_before_mhz=1000.0)]))
        self.assertIn("workload[main]: XCORE spread 11.11% exceeds 10%",
                      problems)

    def test_short_window_fails(self):
        problems = check_benchmark(make_benchmark(workloads=[
            make_workload(window_ms=[1.0, 0.1])]))
        self.assertIn("workload[main].window_ms: window 0.1000 ms is below "
                      "the 0.2 ms floor", problems)

    def test_task_window_floor_rejects_a_short_window(self):
        document = make_benchmark(workloads=[
            make_workload(window_ms=[0.5, 0.6])])
        self.assertEqual(check_benchmark(document), [])
        problems = check_benchmark(document, window_floor_ms=2.0)
        self.assertIn("workload[main].window_ms: window 0.5000 ms is below "
                      "the 2.0 ms floor", problems)

    def test_task_window_floor_accepts_a_long_window(self):
        document = make_benchmark(workloads=[
            make_workload(window_ms=[2.5, 2.6])])
        self.assertEqual(check_benchmark(document, window_floor_ms=2.0), [])

    def test_frozen_floor_requires_raw_windows_for_both_arms(self):
        workload = make_workload()
        del workload["window_ms"]
        del workload["baseline_window_ms"]
        problems = check_benchmark(make_benchmark(workloads=[workload]),
                                   window_floor_ms=2.0)
        self.assertIn(
            "workload[main].window_ms: required to check the 2 ms frozen "
            "floor; record the raw per-window durations", problems)
        self.assertIn(
            "workload[main].baseline_window_ms: required to check the 2 ms "
            "frozen floor; record the raw per-window durations", problems)

    def test_frozen_floor_requires_the_missing_arm_only(self):
        workload = make_workload()
        del workload["baseline_window_ms"]
        problems = check_benchmark(make_benchmark(workloads=[workload]),
                                   window_floor_ms=2.0)
        self.assertIn(
            "workload[main].baseline_window_ms: required to check the 2 ms "
            "frozen floor; record the raw per-window durations", problems)
        self.assertFalse(any(".window_ms: required" in problem
                             for problem in problems))

    def test_frozen_floor_uses_raw_windows_not_per_call_samples(self):
        # samples * burst is above the floor; the raw windows are below it.
        document = make_benchmark(workloads=[
            make_workload(window_ms=[1.0, 1.1], samples=[0.04, 0.041])])
        problems = check_benchmark(document, window_floor_ms=2.0)
        self.assertIn(
            "workload[main].window_ms: window 1.0000 ms is below the 2.0 ms "
            "floor", problems)

    def test_schema_floor_keeps_raw_windows_optional(self):
        workload = make_workload()
        del workload["window_ms"]
        del workload["baseline_window_ms"]
        self.assertEqual(
            check_benchmark(make_benchmark(workloads=[workload])), [])

    def test_duplicate_workload_names_fail(self):
        document = make_benchmark(workloads=[make_workload(), make_workload()])
        self.assertIn("workload[main]: duplicate name", check_benchmark(document))

    def test_invalid_flag_fails(self):
        workload = make_workload(valid=False)
        self.assertIn("workload[main]: marked valid=false",
                      check_benchmark(make_benchmark(workloads=[workload])))
        self.assertIn("benchmark: marked valid=false",
                      check_benchmark(make_benchmark(valid=False)))


class BenchmarkCheckCliTest(unittest.TestCase):
    def _write(self, tmp: str, document: dict, name: str = "benchmark.json") -> Path:
        path = Path(tmp) / name
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_check_command_passes_valid_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, make_benchmark())
            code = kda.main(["check-benchmark", "--benchmark", str(path)])
        self.assertEqual(code, 0)

    def test_check_command_fails_invalid_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, make_benchmark(unit="us"))
            code = kda.main(["check-benchmark", "--benchmark", str(path)])
        self.assertEqual(code, 5)

    def test_check_command_reports_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = kda.main(["check-benchmark", "--benchmark",
                             str(Path(tmp) / "missing.json")])
        self.assertEqual(code, 5)

    def _run(self, tmp: str, stage: str, *extra: str) -> int:
        backend = MagicMock()
        backend.prepare_env.return_value = dict(os.environ)
        argv = ["run", "--stage", stage,
                "--log-dir", str(Path(tmp) / "logs"), *extra]
        with patch.object(stage_runner, "get_backend", return_value=backend):
            return kda.main(argv)

    def test_run_check_benchmark_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, make_benchmark())
            code = self._run(
                tmp, "benchmark", "--expect-json", str(path),
                "--check-benchmark",
                "--", "bash", "-c", "true")
            check = json.loads(
                (Path(tmp) / "logs" / "evidence_check.json").read_text())
        self.assertEqual(code, 0)
        self.assertTrue(check["benchmark"][str(path.resolve())]["passed"])

    def test_run_check_benchmark_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, make_benchmark(workloads=[
                make_workload(aa_measured_pct=4.0)]))
            code = self._run(
                tmp, "benchmark", "--expect-json", str(path),
                "--check-benchmark",
                "--", "bash", "-c", "true")
            check = json.loads(
                (Path(tmp) / "logs" / "evidence_check.json").read_text())
        self.assertEqual(code, 5)
        entry = check["benchmark"][str(path.resolve())]
        self.assertFalse(entry["passed"])
        self.assertTrue(any("measured A/A" in problem
                            for problem in entry["problems"]))

    def test_run_check_benchmark_requires_benchmark_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, make_benchmark())
            code = self._run(
                tmp, "validate", "--expect-json", str(path),
                "--check-benchmark", "--", "bash", "-c", "true")
        self.assertEqual(code, 2)

    def test_run_check_benchmark_requires_expect_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = self._run(tmp, "benchmark", "--check-benchmark",
                             "--", "bash", "-c", "true")
        self.assertEqual(code, 2)

    def test_check_command_expected_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, make_benchmark())
            matched = kda.main(["check-benchmark", "--benchmark", str(path),
                                "--device", "4"])
            mismatched = kda.main(["check-benchmark", "--benchmark",
                                   str(path), "--device", "5"])
        self.assertEqual(matched, 0)
        self.assertEqual(mismatched, 5)

    def test_run_check_benchmark_expected_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, make_benchmark())
            code = self._run(
                tmp, "benchmark", "--expect-json", str(path),
                "--check-benchmark", "--device", "5",
                "--", "bash", "-c", "true")
            check = json.loads(
                (Path(tmp) / "logs" / "evidence_check.json").read_text())
        self.assertEqual(code, 5)
        self.assertEqual(check["expected_device"], 5)
        problems = check["benchmark"][str(path.resolve())]["problems"]
        self.assertTrue(any("does not match --device 5" in problem
                            for problem in problems))

    def test_check_command_task_window_floor(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, make_benchmark(workloads=[
                make_workload(window_ms=[0.5, 0.6])]))
            default = kda.main(["check-benchmark", "--benchmark", str(path)])
            floored = kda.main(["check-benchmark", "--benchmark", str(path),
                                "--window-floor-ms", "2.0"])
        self.assertEqual(default, 0)
        self.assertEqual(floored, 5)

    def test_run_check_benchmark_task_floor_is_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, make_benchmark(workloads=[
                make_workload(window_ms=[0.5, 0.6])]))
            code = self._run(
                tmp, "benchmark", "--expect-json", str(path),
                "--check-benchmark", "--window-floor-ms", "2.0",
                "--", "bash", "-c", "true")
            check = json.loads(
                (Path(tmp) / "logs" / "evidence_check.json").read_text())
        self.assertEqual(code, 5)
        self.assertEqual(check["window_floor_ms"], 2.0)

    def test_run_check_benchmark_needs_the_benchmark_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, make_benchmark(), name="other.json")
            code = self._run(
                tmp, "benchmark", "--expect-json", str(path),
                "--check-benchmark", "--", "bash", "-c", "true")
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
