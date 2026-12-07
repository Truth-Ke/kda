"""Tests for the checked experiment ledger.

The ledger binds a diagnosis to a real KDA attempt/run and existing raw
evidence. No GPU is required; the attempt directory and evidence files live in
a temporary tree.
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import experiment_ledger  # noqa: E402
import kda  # noqa: E402


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


class ExperimentLedgerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.attempt = self.root / "runs/exp1/experiment_log/attempt-001"
        write_json(self.attempt / "command.json", {"exit_code": 0})
        self.run = self.root / "runs/exp1"
        self.raw = self.run / "raw_sweep.json"
        write_json(self.raw, {"chunks": {"1": 1.0, "8": 1.2}})
        self.diagnosis = self.root / "diagnosis.json"
        write_json(self.diagnosis, {"diagnosis_id": "diag-1",
                                    "hypothesis": "unverified"})
        self.record = {
            "diagnosis_id": "diag-1",
            "experiment_id": "chunk-sweep",
            "candidate_cause": "block scheduling overhead",
            "distinguishes": "fewer chunks remove the B=32 regression",
            "attempt_ref": str(self.attempt),
            "run_ref": str(self.run),
            "outcome": "supported",
            "evidence_refs": [{"path": str(self.raw),
                               "what": "per-chunk device-event medians"}],
            "scope": {"operator": "any_operator", "workload": "large",
                      "device": "1"},
        }

    def tearDown(self):
        self.tmp.cleanup()

    def problems(self, records=None, diagnosis=None):
        return experiment_ledger.check(
            records if records is not None else [self.record], self.root,
            diagnosis)

    def test_valid_ledger_passes(self):
        self.assertEqual(self.problems(), [])
        loaded, problems = experiment_ledger.load(
            self._write_ledger(), self.root)
        self.assertEqual(problems, [])
        self.assertEqual(experiment_ledger.outcomes(loaded),
                         {"total": 1, "supported": 1, "refuted": 0,
                          "inconclusive": 0})

    def _write_ledger(self) -> Path:
        path = self.root / "experiments.jsonl"
        path.write_text(json.dumps(self.record) + "\n", encoding="utf-8")
        return path

    def test_missing_required_fields_are_reported(self):
        problems = self.problems([{}])
        for key in experiment_ledger.REQUIRED:
            self.assertTrue(any(f"{key} is required" in problem
                                for problem in problems), key)

    def test_invalid_outcome_is_rejected(self):
        self.record["outcome"] = "maybe"
        problems = self.problems()
        self.assertTrue(any("outcome must be one of" in problem
                            for problem in problems))

    def test_supported_outcome_needs_a_data_artifact(self):
        prose = self.root / "notes.md"
        prose.write_text("the sweep looked better", encoding="utf-8")
        self.record["evidence_refs"] = [{"path": str(prose), "what": "notes"}]
        problems = self.problems()
        self.assertTrue(any("needs a non-empty data artifact" in problem
                            for problem in problems))

    def test_inconclusive_outcome_may_cite_a_failed_attempt_artifact(self):
        log = self.run / "profile.json"
        write_json(log, {"status": "manual_required"})
        self.record["outcome"] = "inconclusive"
        self.record["evidence_refs"] = [{"path": str(log),
                                         "what": "profiler unavailable"}]
        self.assertEqual(self.problems(), [])

    def test_attempt_or_run_reference_is_required(self):
        del self.record["attempt_ref"]
        del self.record["run_ref"]
        problems = self.problems()
        self.assertTrue(any("attempt_ref or run_ref is required" in problem
                            for problem in problems))

    def test_attempt_ref_must_be_a_real_kda_attempt(self):
        empty = self.root / "not-an-attempt"
        empty.mkdir()
        self.record["attempt_ref"] = str(empty)
        problems = self.problems()
        self.assertTrue(any("not a KDA attempt directory" in problem
                            for problem in problems))

    def test_missing_evidence_file_is_rejected(self):
        self.record["evidence_refs"][0]["path"] = str(
            self.root / "raw_missing.json")
        problems = self.problems()
        self.assertTrue(any("evidence file does not exist" in problem
                            for problem in problems))

    def test_evidence_hash_is_checked_when_present(self):
        digest = hashlib.sha256(self.raw.read_bytes()).hexdigest()
        self.record["evidence_refs"][0]["sha256"] = digest
        self.assertEqual(self.problems(), [])
        self.record["evidence_refs"][0]["sha256"] = "0" * 64
        problems = self.problems()
        self.assertTrue(any("sha256 does not match" in problem
                            for problem in problems))

    def test_duplicate_experiment_id_is_rejected(self):
        second = dict(self.record)
        second["candidate_cause"] = "memory bandwidth"
        problems = self.problems([self.record, second])
        self.assertTrue(any("duplicate experiment_id" in problem
                            for problem in problems))

    def test_duplicate_cause_within_a_diagnosis_is_rejected(self):
        second = dict(self.record)
        second["experiment_id"] = "second"
        problems = self.problems([self.record, second])
        self.assertTrue(any("not distinct within diagnosis" in problem
                            for problem in problems))

    def test_same_cause_in_a_different_diagnosis_is_allowed(self):
        second = dict(self.record)
        second["experiment_id"] = "second"
        second["diagnosis_id"] = "diag-2"
        self.assertEqual(self.problems([self.record, second]), [])

    def test_diagnosis_binding_matches_the_id(self):
        problems = self.problems(diagnosis={"diagnosis_id": "diag-2"})
        self.assertTrue(any("does not match the diagnosis" in problem
                            for problem in problems))

    def test_diagnosis_without_an_id_cannot_bind(self):
        problems = self.problems(diagnosis={"hypothesis": "unverified"})
        self.assertTrue(any("diagnosis_id is required" in problem
                            for problem in problems))

    def test_relative_evidence_paths_use_the_base_dir(self):
        self.record["evidence_refs"][0]["path"] = "runs/exp1/raw_sweep.json"
        self.record["attempt_ref"] = "runs/exp1/experiment_log/attempt-001"
        self.record["run_ref"] = "runs/exp1"
        self.assertEqual(self.problems(), [])

    def test_record_is_operator_neutral(self):
        for operator in ("mctlass", "mcoplib", "some_other_operator"):
            self.record["scope"]["operator"] = operator
            self.assertEqual(self.problems(), [], operator)

    def test_cli_exit_codes_and_output(self):
        ledger = self._write_ledger()
        output = self.root / "check.json"
        from rsi import kda_rsi as rsi_cli
        rc = rsi_cli.main(["check-experiments", "--experiments", str(ledger),
                           "--diagnosis", str(self.diagnosis),
                           "--output", str(output)])
        self.assertEqual(rc, kda.EXIT_OK)
        result = json.loads(output.read_text())
        self.assertTrue(result["passed"])
        self.assertEqual(result["outcomes"]["supported"], 1)
        self.record["outcome"] = "maybe"
        ledger.write_text(json.dumps(self.record) + "\n", encoding="utf-8")
        from rsi import kda_rsi as rsi_cli
        rc = rsi_cli.main(["check-experiments", "--experiments", str(ledger),
                           "--diagnosis", str(self.diagnosis)])
        self.assertEqual(rc, kda.EXIT_EVIDENCE)


if __name__ == "__main__":
    unittest.main()
