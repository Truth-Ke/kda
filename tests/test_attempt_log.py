"""Tests for attempt-scoped stage evidence.

No GPU is required. The CLI tests run a trivial shell command twice in one
log directory and inspect the archive, the ledger and the declared-evidence
snapshot.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import attempt_log  # noqa: E402
import kda  # noqa: E402
import stage_runner  # noqa: E402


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
    document = {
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
    document.update(overrides)
    return document


def write_document(path: Path, document: dict) -> list[str]:
    """An argv that writes `document` to `path` (no shell, no quoting games)."""
    return [
        sys.executable, "-c",
        "import json, sys; json.dump(json.loads(sys.argv[1]), "
        "open(sys.argv[2], 'w'))",
        json.dumps(document), str(path),
    ]


class AttemptFileTest(unittest.TestCase):
    def test_first_attempt_starts_at_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            attempt = attempt_log.open_attempt(tmp)
            marker = json.loads(
                (Path(tmp) / attempt_log.MARKER_NAME).read_text())
            self.assertEqual(attempt.number, 1)
            self.assertEqual(marker["attempt"], 1)
            self.assertFalse((Path(tmp) / attempt_log.ATTEMPTS_DIR).exists())
            self.assertFalse(attempt.directory.exists())

    def test_retry_archives_the_previous_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            attempt_log.open_attempt(root)
            files = {
                "command.json": '{"attempt": 1, "exit_code": 7}',
                "stdout.log": "first\n",
                "stderr.log": "bad\n",
                "artifacts.json": "{}",
                "evidence_check.json": "{}",
            }
            for name, text in files.items():
                (root / name).write_text(text)
            attempt = attempt_log.open_attempt(root)
            archive = root / attempt_log.ATTEMPTS_DIR / "attempt_001"
            self.assertEqual(attempt.number, 2)
            self.assertEqual(
                (archive / "command.json").read_text(), files["command.json"])
            self.assertEqual((archive / "stdout.log").read_text(), "first\n")
            self.assertTrue((archive / "stderr.log").exists())
            self.assertTrue((archive / attempt_log.MARKER_NAME).exists())
            self.assertFalse((root / "stdout.log").exists())
            self.assertEqual(
                json.loads((root / attempt_log.MARKER_NAME).read_text()
                           )["attempt"], 2)

    def test_task_owned_files_are_not_moved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            attempt_log.open_attempt(root)
            for name in ("manifest.json", "source.sha256", "binary.sha256",
                         "runner", "clock_before.json"):
                (root / name).write_text(name)
            attempt_log.open_attempt(root)
            for name in ("manifest.json", "source.sha256", "binary.sha256",
                         "runner", "clock_before.json"):
                self.assertTrue((root / name).exists(), name)

    def test_crashed_attempt_keeps_its_number(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / attempt_log.MARKER_NAME).write_text(
                json.dumps({"attempt": 2}))
            (root / "stdout.log").write_text("partial\n")
            attempt = attempt_log.open_attempt(root)
            archive = root / attempt_log.ATTEMPTS_DIR / "attempt_002"
            self.assertEqual(attempt.number, 3)
            self.assertEqual((archive / "stdout.log").read_text(), "partial\n")

    def test_legacy_log_directory_is_archived_as_attempt_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "command.json").write_text(
                '{"stage": "build", "exit_code": 0}')
            (root / "stdout.log").write_text("legacy\n")
            attempt = attempt_log.open_attempt(root)
            archive = root / attempt_log.ATTEMPTS_DIR / "attempt_001"
            self.assertEqual(attempt.number, 2)
            self.assertTrue((archive / "command.json").exists())
            self.assertEqual((archive / "stdout.log").read_text(), "legacy\n")

    def test_ledger_numbers_advance_the_attempt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            attempt_log.append_ledger(root, {"attempt": 1})
            attempt_log.append_ledger(root, {"attempt": 2})
            attempt = attempt_log.open_attempt(root)
            self.assertEqual(attempt.number, 3)

    def test_ledger_ignores_malformed_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / attempt_log.LEDGER_NAME).write_text(
                '{"attempt": 1}\nnot json\n\n{"attempt": 2}\n')
            attempt = attempt_log.open_attempt(root)
            self.assertEqual(attempt.number, 3)


class AttemptCliTest(unittest.TestCase):
    def run_stage(self, tmp: str, *extra: str, command: list[str]
                  ) -> tuple[int, str]:
        backend = MagicMock()
        backend.prepare_env.return_value = dict(os.environ)
        argv = ["run", "--stage", "benchmark",
                "--log-dir", str(Path(tmp) / "logs"), *extra, "--", *command]
        captured = io.StringIO()
        with patch.object(stage_runner, "get_backend", return_value=backend), \
                contextlib.redirect_stdout(captured):
            code = kda.main(argv)
        return code, captured.getvalue()

    def test_retry_preserves_the_failed_stage_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _ = self.run_stage(
                tmp, command=["bash", "-c", "printf first; exit 7"])
            self.assertEqual(code, 7)
            code, summary = self.run_stage(
                tmp, command=["bash", "-c", "printf second"])
            self.assertEqual(code, 0)
            root = Path(tmp) / "logs"
            archive = root / "attempts" / "attempt_001"
            failed = json.loads((archive / "command.json").read_text())
            latest = json.loads((root / "command.json").read_text())
            ledger = [json.loads(line) for line in
                      (root / "attempts.jsonl").read_text().splitlines()
                      if line.strip()]
            first_out = (archive / "stdout.log").read_text()
        self.assertEqual(failed["exit_code"], 7)
        self.assertEqual(failed["attempt"], 1)
        self.assertEqual(first_out, "first")
        self.assertEqual(latest["exit_code"], 0)
        self.assertEqual(latest["attempt"], 2)
        self.assertEqual([entry["attempt"] for entry in ledger], [1, 2])
        self.assertEqual([entry["exit_code"] for entry in ledger], [7, 0])
        self.assertEqual(json.loads(summary)["attempt"], 2)

    def test_declared_evidence_survives_a_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "benchmark.json"
            failed_doc = make_benchmark(workloads=[
                make_workload(aa_measured_pct=4.0)])
            code, _ = self.run_stage(
                tmp, "--expect-json", str(path), "--check-benchmark",
                "--window-floor-ms", "2.0",
                command=write_document(path, failed_doc))
            self.assertEqual(code, 5)
            code, _ = self.run_stage(
                tmp, "--expect-json", str(path), "--check-benchmark",
                "--window-floor-ms", "2.0",
                command=write_document(path, make_benchmark()))
            self.assertEqual(code, 0)
            root = Path(tmp) / "logs"
            archive = root / "attempts" / "attempt_001"
            copied = archive / "declared" / "00_benchmark.json"
            copied_doc = json.loads(copied.read_text())
            archived_artifacts = json.loads(
                (archive / "artifacts.json").read_text())["artifacts"]
            archived_check = json.loads(
                (archive / "evidence_check.json").read_text())
            ledger = [json.loads(line) for line in
                      (root / "attempts.jsonl").read_text().splitlines()
                      if line.strip()]
        self.assertEqual(
            copied_doc["workloads"][0]["aa_measured_pct"], 4.0)
        declared = [record for record in archived_artifacts
                    if record["declared"]]
        self.assertEqual(len(declared), 1)
        self.assertEqual(declared[0]["declared_copy"], str(copied))
        self.assertTrue(declared[0]["json_valid"])
        self.assertTrue(declared[0]["fresh"])
        failure = archived_check["benchmark"][str(path.resolve())]
        self.assertFalse(failure["passed"])
        self.assertTrue(any("measured A/A" in problem
                            for problem in failure["problems"]))
        self.assertFalse(ledger[0]["benchmark_check"]["passed"])
        self.assertTrue(any("measured A/A" in problem
                            for problem in
                            ledger[0]["benchmark_check"]["problems"]))
        self.assertTrue(ledger[1]["benchmark_check"]["passed"])

    def test_ledger_records_provenance_and_declared_evaluator(self):
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp) / "reference.py"
            reference.write_text("reference v1\n", encoding="utf-8")
            code, _ = self.run_stage(
                tmp, "--evaluator-file", str(reference),
                command=["bash", "-c", "true"])
            self.assertEqual(code, 0)
            root = Path(tmp) / "logs"
            first = [json.loads(line) for line in
                     (root / "attempts.jsonl").read_text().splitlines()
                     if line.strip()][0]
            first_provenance = first["provenance"]
            reference.write_text("reference v2\n", encoding="utf-8")
            code, _ = self.run_stage(
                tmp, "--evaluator-file", str(reference),
                command=["bash", "-c", "true"])
            self.assertEqual(code, 0)
            second = [json.loads(line) for line in
                      (root / "attempts.jsonl").read_text().splitlines()
                      if line.strip()][1]
        self.assertRegex(first_provenance["tool_sha256"],
                         r"^[0-9a-f]{64}$")
        self.assertIn(str(reference), first_provenance["evaluator_files"])
        self.assertNotEqual(first_provenance["evaluator_sha256"],
                            second["provenance"]["evaluator_sha256"])
        if first_provenance["agent_commit"] is not None:
            self.assertRegex(first_provenance["agent_commit"],
                             r"^[0-9a-f]{40}$")

    def test_missing_declared_json_is_recorded_in_the_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _ = self.run_stage(
                tmp, "--expect-json", str(Path(tmp) / "missing.json"),
                command=["bash", "-c", "true"])
            self.assertEqual(code, 5)
            ledger = [json.loads(line) for line in
                      (Path(tmp) / "logs" / "attempts.jsonl").read_text(
                      ).splitlines() if line.strip()]
        self.assertEqual(len(ledger), 1)
        declared = ledger[0]["declared"]
        self.assertEqual(len(declared), 1)
        self.assertFalse(declared[0]["json_valid"])
        self.assertEqual(declared[0]["json_error"], "missing")
        self.assertIsNone(declared[0]["copy"])


if __name__ == "__main__":
    unittest.main()
