"""Tests for the checked profiler-diagnosis record.

No GPU is required: the profile backend is mocked and every raw artifact lives
in a temporary profile directory.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import kda  # noqa: E402
import profile_diagnosis  # noqa: E402
from platforms.base import ProfileResult  # noqa: E402


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


class DiagnosisCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.profile = Path(self.tmp.name) / "profile"
        self.raw = self.profile / "raw" / "clock.json"
        write_json(self.raw, {"xcore_mhz": 1125, "xcore_state": "boost"})
        self.record = {
            "tool": "mx-smi",
            "scope": {"operator": "block_sparse_offsets",
                      "workload": "main", "device": "CUDA_VISIBLE_DEVICES=1"},
            "observed": [{
                "metric": "xcore_mhz", "value": 1125, "unit": "MHz",
                "tool": "mx-smi", "artifact": "raw/clock.json",
            }],
            "hypothesis": "the measured kernel is launch-bound at this size",
            "evidence_refs": [{"path": "raw/clock.json",
                               "what": "clock sample after warm-up"}],
            "next_experiments": [{
                "experiment": "time a 4x larger position range",
                "candidate_cause": "launch overhead",
                "distinguishes": "a flat per-call cost does not grow with size",
            }],
        }

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_record_passes(self):
        self.assertEqual(profile_diagnosis.check(self.record, self.profile), [])

    def test_artifact_hash_is_checked_when_present(self):
        import hashlib
        digest = hashlib.sha256(self.raw.read_bytes()).hexdigest()
        self.record["observed"][0]["sha256"] = digest
        self.assertEqual(profile_diagnosis.check(self.record, self.profile), [])
        self.record["observed"][0]["sha256"] = "0" * 64
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("sha256 does not match" in p for p in problems))

    def test_missing_required_fields_are_reported(self):
        problems = profile_diagnosis.check({}, self.profile)
        for key in ("tool", "scope", "observed", "hypothesis",
                    "evidence_refs", "next_experiments"):
            self.assertTrue(any(f"diagnosis: {key} is required" in p
                                for p in problems), key)

    def test_observed_requires_a_raw_artifact(self):
        del self.record["observed"][0]["artifact"]
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("artifact is required" in p for p in problems))
        self.record["observed"][0]["artifact"] = "raw/missing.json"
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("artifact does not exist" in p for p in problems))

    def test_observed_artifact_cannot_escape_the_profile_dir(self):
        outside = Path(self.tmp.name) / "benchmark.json"
        write_json(outside, {})
        self.record["observed"][0]["artifact"] = "../benchmark.json"
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("inside the profile output directory" in p
                            for p in problems))

    def test_nvidia_counter_names_are_rejected(self):
        self.record["observed"][0]["metric"] = "dram__bytes.sum"
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("NVIDIA counter" in p for p in problems))

    def test_derived_data_is_not_observed(self):
        self.record["observed"][0]["estimated"] = True
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("not observed" in p for p in problems))

    def test_hypothesis_must_be_text(self):
        self.record["hypothesis"] = " "
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("hypothesis" in p for p in problems))

    def test_next_experiments_need_distinct_causes(self):
        self.record["next_experiments"].append(
            dict(self.record["next_experiments"][0]))
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("not distinct" in p for p in problems))
        self.record["next_experiments"] = []
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("non-empty list" in p for p in problems))

    def test_invalid_tool_is_rejected(self):
        self.record["tool"] = "ncu"
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("tool must be one of" in p for p in problems))

    def test_roofline_needs_a_measured_denominator(self):
        self.record["roofline"] = {"value_pct": 80.0}
        problems = profile_diagnosis.check(self.record, self.profile)
        self.assertTrue(any("roofline" in p for p in problems))
        self.record["roofline"] = {
            "value_pct": 12.0,
            "denominator": {"name": "measured copy bandwidth",
                            "artifact": "raw/clock.json"},
        }
        self.assertEqual(profile_diagnosis.check(self.record, self.profile), [])


class DiagnosisCliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.profile = self.root / "profile"
        self.diagnosis = self.root / "diagnosis.json"
        write_json(self.profile / "raw" / "clock.json", {"xcore_mhz": 1125})
        self.record = {
            "tool": "mx-smi",
            "scope": {"operator": "op", "workload": "main"},
            "observed": [{"metric": "xcore_mhz", "value": 1125, "unit": "MHz",
                          "tool": "mx-smi", "artifact": "raw/clock.json"}],
            "hypothesis": "unverified",
            "evidence_refs": [{"path": "raw/clock.json", "what": "clock"}],
            "next_experiments": [{
                "experiment": "measure a second size",
                "candidate_cause": "launch bound",
                "distinguishes": "cost scales with work",
            }],
        }

    def tearDown(self):
        self.tmp.cleanup()

    def test_check_diagnosis_cli_exit_codes(self):
        write_json(self.diagnosis, self.record)
        output = self.root / "check.json"
        rc = kda.main(["check-diagnosis", "--diagnosis", str(self.diagnosis),
                       "--profile-dir", str(self.profile),
                       "--output", str(output)])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(output.read_text())["passed"])
        self.record["observed"][0]["artifact"] = "raw/missing.json"
        write_json(self.diagnosis, self.record)
        rc = kda.main(["check-diagnosis", "--diagnosis", str(self.diagnosis),
                       "--profile-dir", str(self.profile)])
        self.assertEqual(rc, kda.EXIT_EVIDENCE)

    def test_profile_records_the_check_path(self):
        write_json(self.diagnosis, self.record)
        fake = type("Backend", (), {
            "profile": lambda self, spec: ProfileResult(
                status="completed", output_dir=Path(spec.output_dir),
                returncode=0, tool_version="test", timeout_s=1.0),
        })()
        with patch.object(kda, "get_backend", return_value=fake):
            rc = kda.main([
                "profile", "--tool", "mctracer",
                "--output-dir", str(self.profile),
                "--diagnosis", str(self.diagnosis), "--", "true"])
        self.assertEqual(rc, 0)
        check = json.loads((self.profile / "diagnosis_check.json").read_text())
        self.assertTrue(check["passed"])
        payload = json.loads((self.profile / "profile.json").read_text())
        self.assertTrue(payload["diagnosis"]["passed"])
        self.assertTrue(payload["diagnosis"]["check"].endswith(
            "diagnosis_check.json"))

    def test_profile_fails_on_an_invalid_diagnosis_even_when_profiling_works(self):
        self.record["tool"] = "ncu"
        write_json(self.diagnosis, self.record)
        fake = type("Backend", (), {
            "profile": lambda self, spec: ProfileResult(
                status="completed", output_dir=Path(spec.output_dir),
                returncode=0, tool_version="test", timeout_s=1.0),
        })()
        with patch.object(kda, "get_backend", return_value=fake):
            rc = kda.main([
                "profile", "--tool", "mctracer",
                "--output-dir", str(self.profile),
                "--diagnosis", str(self.diagnosis), "--", "true"])
        self.assertEqual(rc, kda.EXIT_EVIDENCE)


if __name__ == "__main__":
    unittest.main()
