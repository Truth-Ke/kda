"""Tests for the A/A-adjusted paired log-speedup helper and CLI."""

from __future__ import annotations

import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import kda  # noqa: E402
from rsi import kda_rsi as rsi_cli  # noqa: E402
from rsi import paired_stats  # noqa: E402


class PairedStatsTest(unittest.TestCase):
    def test_aa_adjustment_and_ci(self):
        rows = [
            {"name": "a", "family": "f1", "baseline_median_ms": 10.0,
             "candidate_median_ms": 9.0, "aa_measured_pct": 0.5},
            {"name": "b", "family": "f1", "baseline_median_ms": 10.0,
             "candidate_median_ms": 10.0, "aa_measured_pct": 1.0},
            {"name": "c", "family": "f2", "baseline_median_ms": 10.0,
             "candidate_median_ms": 11.0, "aa_measured_pct": 2.0},
            {"name": "d", "family": "f2", "baseline_median_ms": 10.0,
             "candidate_median_ms": 8.0, "aa_measured_pct": 0.0},
        ]
        result = paired_stats.paired_log_speedup_ci(rows)
        self.assertEqual(result["n"], 4)
        self.assertTrue(result["aa_adjusted"])
        expected = []
        for baseline, candidate, aa in ((10, 9, 0.5), (10, 10, 1.0),
                                        (10, 11, 2.0), (10, 8, 0.0)):
            log = math.log(baseline / candidate)
            expected.append(math.copysign(
                max(abs(log) - math.log1p(aa / 100.0), 0.0), log))
        self.assertAlmostEqual(result["mean_log"], sum(expected) / 4)
        self.assertLess(result["ci_low_log"], result["mean_log"])
        self.assertGreater(result["ci_high_log"], result["mean_log"])
        self.assertEqual(set(result["families"]), {"f1", "f2"})
        self.assertEqual(result["family_counts"], {"f1": 2, "f2": 2})
        self.assertAlmostEqual(result["mean_aa_pct"], 0.875)

    def test_a_a_noise_can_remove_a_small_effect(self):
        result = paired_stats.paired_log_speedup_ci([
            {"name": "a", "baseline_median_ms": 10.0,
             "candidate_median_ms": 10.0 / 1.04,
             "aa_measured_pct": 4.0},
            {"name": "b", "baseline_median_ms": 10.0,
             "candidate_median_ms": 10.0 / 1.04,
             "aa_measured_pct": 4.0},
        ])
        self.assertAlmostEqual(result["items"][0]["adjusted_log_speedup"], 0.0)
        self.assertAlmostEqual(result["geometric_speedup"], 1.0)

    def test_negative_effect(self):
        result = paired_stats.paired_log_speedup_ci([
            {"name": "a", "baseline_median_ms": 10.0,
             "candidate_median_ms": 12.0, "aa_measured_pct": 0.5},
            {"name": "b", "baseline_median_ms": 10.0,
             "candidate_median_ms": 12.0, "aa_measured_pct": 0.5},
        ])
        self.assertLess(result["geometric_speedup"], 1.0)
        self.assertLess(result["geometric_ci_high"], 1.0)

    def test_mde_flag(self):
        result = paired_stats.paired_log_speedup_ci([
            {"name": "a", "baseline_median_ms": 10.0,
             "candidate_median_ms": 8.0, "aa_measured_pct": 0.1},
            {"name": "b", "baseline_median_ms": 10.0,
             "candidate_median_ms": 8.0, "aa_measured_pct": 0.1},
        ], mde_pct=3.0)
        self.assertTrue(result["mde_exceeded"])

    def test_one_item_is_rejected(self):
        with self.assertRaises(paired_stats.PairedStatsError):
            paired_stats.paired_log_speedup_ci([
                {"name": "a", "baseline_median_ms": 10.0,
                 "candidate_median_ms": 8.0, "aa_measured_pct": 0.1}])

    def test_missing_aa_is_rejected(self):
        with self.assertRaises(paired_stats.PairedStatsError):
            paired_stats.paired_log_speedup_ci([
                {"name": "a", "baseline_median_ms": 10.0,
                 "candidate_median_ms": 8.0},
                {"name": "b", "baseline_median_ms": 10.0,
                 "candidate_median_ms": 8.0}])

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            benchmark = root / "benchmark.json"
            benchmark.write_text(json.dumps({"workloads": [
                {"name": "main", "median_ms": 9.0,
                 "baseline_median_ms": 10.0, "aa_measured_pct": 0.5},
                {"name": "guard", "median_ms": 11.0,
                 "baseline_median_ms": 10.0, "aa_measured_pct": 0.5},
            ]}), encoding="utf-8")
            output = root / "stats.json"
            code = rsi_cli.main([
                "paired-stats", "--benchmark", str(benchmark),
                "--family", "f1", "--output", str(output)])
            self.assertEqual(code, 0)
            result = json.loads(output.read_text())
            self.assertEqual(result["n"], 2)
            self.assertEqual(result["families"]["f1"]["n"], 2)

    def test_cli_requires_family_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            benchmark = root / "benchmark.json"
            benchmark.write_text(json.dumps({"workloads": [
                {"name": "main", "median_ms": 9.0,
                 "baseline_median_ms": 10.0, "aa_measured_pct": 0.5},
                {"name": "guard", "median_ms": 11.0,
                 "baseline_median_ms": 10.0, "aa_measured_pct": 0.5},
            ]}), encoding="utf-8")
            code = rsi_cli.main([
                "paired-stats", "--benchmark", str(benchmark),
                "--family", "a", "--family", "b"])
            self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
