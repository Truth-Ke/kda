"""Tests for the live campaign-evidence collector and check."""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from rsi import campaign  # noqa: E402
from rsi import campaign_evidence  # noqa: E402
import kda  # noqa: E402
from rsi import kda_rsi as rsi_cli  # noqa: E402
import provenance  # noqa: E402
from test_campaign import default_layout  # noqa: E402

TOOL_FILES = {"scripts/kda.py": "c" * 64}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: dict) -> str:
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return sha(path)


def write_jsonl(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(record, sort_keys=True) + "\n"
                            for record in records), encoding="utf-8")


class EvidenceFixture:
    """A minimal but complete live campaign directory."""

    def __init__(self, root: Path):
        self.root = root
        layout = default_layout(root)
        self.path = layout["path"]
        self.contract = campaign.load(self.path)

    def write_decision(self, decision: dict) -> None:
        """Writes test-decision.json and keeps the verification binding live."""
        write_json(self.root / "test-decision.json", decision)
        verification_path = self.root / "verification.json"
        if verification_path.is_file():
            verification = json.loads(
                verification_path.read_text(encoding="utf-8"))
            verification["test_decision_sha256"] = sha(
                self.root / "test-decision.json")
            write_json(verification_path, verification)

    def build(self) -> None:
        contract = self.contract
        directory = self.root
        run = directory / "runs" / "run_001" / "build"
        run.mkdir(parents=True, exist_ok=True)
        write_json(run / "manifest.json", {
            "run_id": "run_001", "candidate_id": "candidate_000",
            "source_sha256": "1" * 64, "binary_sha256": "2" * 64})
        (run / "attempts.jsonl").write_text(
            json.dumps({"attempt": 1, "exit_code": 0}) + "\n",
            encoding="utf-8")
        stage = {
            "stage": "build", "run_id": "run_001", "attempt": 1,
            "exit_code": 0, "formal": False,
            "log_dir": str(run),
        }
        write_jsonl(directory / "ledgers" / "alpha.jsonl", [stage])
        write_jsonl(directory / "ledgers" / "beta.jsonl", [
            {"stage": "validate", "run_id": "run_001", "attempt": 1,
             "exit_code": 0, "formal": False, "log_dir": str(run)}])
        campaign_evidence.collect(directory)
        preflight = write_json(directory / "campaign-preflight.json", {
            "campaign_id": contract["campaign_id"],
            "manifest_sha256": contract["manifest_sha256"],
            "split_sha256": contract["split_sha256"],
            "passed": True,
            "packages": {package_id: {"passed": True}
                         for package_id in contract["packages"]},
        })
        tool = {"sha256": "b" * 64, "files": dict(TOOL_FILES)}
        freeze = {
            "schema": "kda-campaign-freeze/2",
            "campaign_id": contract["campaign_id"],
            "manifest_path": contract["manifest_path"],
            "manifest_sha256": contract["manifest_sha256"],
            "split_sha256": contract["split_sha256"],
            "kda_commit": "a" * 40,
            "wiki_commit": None,
            "dirty": False,
            "tool_sha256": tool["sha256"],
            "tool_files": tool["files"],
            "candidate_lineage_sha256": None,
            "packages": {
                package_id: {
                    "manifest_sha256": package["manifest_sha256"],
                    "task_yaml_sha256": package["task_yaml_sha256"],
                    "evaluator_hashes": package["evaluator_hashes"],
                }
                for package_id, package in contract["packages"].items()
            },
            "preflight": {
                "path": str(directory / "campaign-preflight.json"),
                "sha256": preflight,
                "campaign_id": contract["campaign_id"],
                "manifest_sha256": contract["manifest_sha256"],
                "passed": True,
            },
            "frozen_at": "2026-12-06T00:00:00+00:00",
        }
        write_json(directory / "campaign-freeze.json", freeze)
        spec = directory / "lineage-inputs.json"
        write_json(spec, {"campaign_id": contract["campaign_id"], "runs": []})
        write_json(directory / "campaign-lineage.json", {
            "campaign_id": contract["campaign_id"],
            "manifest_sha256": contract["manifest_sha256"],
            "lineage_sha256": None,
            "spec_path": str(spec),
            "spec_sha256": sha(spec),
            "runs": [],
            "passed": True,
            "problems": [],
        })
        write_json(directory / "selection.json", {
            "campaign_id": contract["campaign_id"], "phase": "selection",
            "selected": [{"candidate_id": "candidate_000"}]})
        family = contract["test_families"][0]
        names = sorted({entry["workload"] for entry in contract["workloads"]
                        if entry["role"] == "test"
                        and entry["operator_family"] == family})
        benchmark_workloads = []
        diagnosis_workloads = []
        for index, name in enumerate(names):
            baseline = 1.0 + index * 0.25
            candidate = baseline * (1.0 - 0.1 * (index + 1))
            benchmark_workloads.append({
                "name": name,
                "median_ms": candidate,
                "baseline_median_ms": baseline,
                "speedup": baseline / candidate,
            })
            diagnosis_workloads.append({
                "name": name,
                "baseline_ms": baseline,
                "candidate_ms": candidate,
                "delta_pct": (baseline - candidate) / baseline * 100.0,
            })
        self.benchmark_path = directory / "test-benchmark.json"
        write_json(self.benchmark_path, {
            "run_id": "run_001", "unit": "ms", "valid": True,
            "workloads": benchmark_workloads})
        self.diagnosis = {
            "family": family,
            "candidate": "candidate_001",
            "baseline": "pinned_baseline",
            "workloads": diagnosis_workloads,
            "likely_cause": "the candidate mapping is bandwidth-bound",
            "missing_technique": "a wider memory mapping is absent",
            "evidence_refs": [
                {"kind": "raw_benchmark", "ref": str(self.benchmark_path)},
            ],
            "next_experiment": {
                "candidate_cause": "scalar load overhead",
                "change": "widen the per-thread mapping",
                "distinguishing_result": "a lower median with equal output",
            },
        }
        self.decision = {
            "campaign_id": contract["campaign_id"], "phase": "test",
            "selected": [{"candidate_id": "candidate_001"}],
            "test_package": {"package_id": "pkg-gamma", "run_id": "run_001"},
            "transfer_diagnosis": self.diagnosis,
        }
        self.write_decision(self.decision)
        experiments = directory / "experiments.jsonl"
        write_jsonl(experiments, [{"experiment_id": "e1",
                                   "outcome": "supported"}])
        write_json(directory / "experiments_check.json", {
            "passed": True, "experiments": str(experiments)})
        for name in ("issues.jsonl", "decisions.jsonl", "experience.jsonl"):
            write_jsonl(directory / name, [{"id": name}])
        verification = {
            "campaign_id": contract["campaign_id"],
            "manifest_sha256": contract["manifest_sha256"],
            "freeze_sha256": sha(directory / "campaign-freeze.json"),
            "preflight_sha256": preflight,
            "lineage_sha256": sha(directory / "campaign-lineage.json"),
            "selection_sha256": sha(directory / "selection.json"),
            "test_decision_sha256": sha(directory / "test-decision.json"),
            "passed": True,
        }
        write_json(directory / "verification.json", verification)
        self.tool = tool


class CampaignEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.fixture = EvidenceFixture(self.root)
        self.fixture.build()

    def tearDown(self):
        self.temp.cleanup()

    def check(self):
        return campaign_evidence.check(
            self.fixture.contract, self.root,
            tool_sha256=self.fixture.tool["sha256"],
            tool_files=self.fixture.tool["files"])

    def test_experience_retrieval_evidence(self):
        path = self.root / "experience.jsonl"
        base = {
            "campaign_id": self.fixture.contract["campaign_id"],
            "run_id": "run_001", "stage": "campaign",
            "wiki_query": ["bsparse"], "pages_hit": [], "used": [],
            "miss": [], "wrong": [], "target_kernel_executed": None,
            "wall_s": None, "tokens": "not_instrumented",
            "manual_patch": False, "retries": 0, "evidence_gaps": [],
        }
        write_jsonl(path, [base])
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["experience"]["passed"])
        self.assertTrue(any("needs retrieval evidence" in problem
                            for problem in result["problems"]))
        write_jsonl(path, [{
            **base, "pages_hit": ["template-mcoplib-moe-gate", "kernel-moe"],
            "used": ["template-mcoplib-moe-gate"],
        }])
        result = self.check()
        self.assertTrue(result["passed"], result["problems"])
        self.assertTrue(result["checks"]["experience"]["passed"])
        write_jsonl(path, [{
            **base, "pages_hit": ["kernel-moe"],
            "used": ["template-mcoplib-moe-gate"],
        }])
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("not in pages_hit" in problem
                            for problem in result["problems"]))

    def test_transfer_diagnosis_is_required(self):
        decision = json.loads(json.dumps(self.fixture.decision))
        del decision["transfer_diagnosis"]
        self.fixture.write_decision(decision)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertFalse(result["checks"]["transfer_diagnosis"]["passed"])
        self.assertTrue(any("required object is missing" in problem
                            for problem in result["problems"]))

    def test_transfer_diagnosis_evidence_refs_are_required(self):
        decision = json.loads(json.dumps(self.fixture.decision))
        decision["transfer_diagnosis"]["evidence_refs"] = []
        self.fixture.write_decision(decision)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("non-empty list" in problem
                            for problem in result["problems"]))

    def test_transfer_diagnosis_needs_its_raw_benchmark(self):
        decision = json.loads(json.dumps(self.fixture.decision))
        decision["transfer_diagnosis"]["evidence_refs"] = [
            {"kind": "wiki_page", "ref": "technique-vectorized-loads"}]
        self.fixture.write_decision(decision)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("raw_benchmark" in problem
                            for problem in result["problems"]))

    def test_transfer_diagnosis_rejects_a_missing_benchmark(self):
        decision = json.loads(json.dumps(self.fixture.decision))
        decision["transfer_diagnosis"]["evidence_refs"][0]["ref"] = str(
            self.root / "missing-benchmark.json")
        self.fixture.write_decision(decision)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("does not exist" in problem
                            for problem in result["problems"]))

    def test_transfer_diagnosis_rejects_a_mismatched_delta(self):
        decision = json.loads(json.dumps(self.fixture.decision))
        decision["transfer_diagnosis"]["workloads"][0]["delta_pct"] += 5.0
        self.fixture.write_decision(decision)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("does not reproduce" in problem
                            for problem in result["problems"]))

    def test_transfer_diagnosis_wiki_ref_must_be_returned(self):
        decision = json.loads(json.dumps(self.fixture.decision))
        page = "technique-vectorized-loads"
        decision["transfer_diagnosis"]["evidence_refs"].append(
            {"kind": "wiki_page", "ref": page})
        self.fixture.write_decision(decision)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("was not returned" in problem
                            for problem in result["problems"]))
        write_jsonl(self.root / "experience.jsonl", [{
            "campaign_id": self.fixture.contract["campaign_id"],
            "run_id": "run_001", "stage": "test", "wiki_query": [],
            "pages_hit": [page], "used": [], "miss": [], "wrong": [],
            "target_kernel_executed": None, "wall_s": None,
            "tokens": "not_instrumented", "manual_patch": False,
            "retries": 0, "evidence_gaps": [],
        }])
        result = self.check()
        self.assertTrue(result["passed"], result["problems"])
        self.assertTrue(result["checks"]["transfer_diagnosis"]["passed"])

    def add_freeze_check(self, label: str = "alpha-run_001-build",
                         *, output: str | None = None,
                         extra: dict | None = None) -> dict:
        ledger = self.root / campaign_evidence.FREEZE_CHECKS
        directory = self.root / campaign_evidence.FREEZE_CHECK_DIR
        directory.mkdir(parents=True, exist_ok=True)
        _, entries = campaign_evidence.freeze_check_entries(ledger)
        seq = len(entries) + 1
        check_id = f"{label}.{seq:04d}"
        output_name = output or f"{check_id}.json"
        payload = {
            "campaign_id": self.fixture.contract["campaign_id"],
            "manifest_sha256": self.fixture.contract["manifest_sha256"],
            "freeze_sha256": sha(self.root / "campaign-freeze.json"),
            "label": label,
            "check_id": check_id,
            "checked_at": "2026-12-06T00:00:00+00:00",
            "passed": True,
            "output": f"{campaign_evidence.FREEZE_CHECK_DIR}/{output_name}",
        }
        output_path = directory / output_name
        write_json(output_path, payload)
        entry = dict(payload)
        entry.update({
            "schema": "kda-freeze-check/1",
            "output_sha256": sha(output_path),
            "kda_commit": "a" * 40,
        })
        if extra:
            entry.update(extra)
        return campaign_evidence.append_freeze_check(ledger, entry)

    def write_freeze_checks(self, records: list[dict],
                            *, renumber: bool = True) -> None:
        """Rewrites the ledger from records with a valid chain by default.

        `renumber=False` keeps the original seq values, which simulates a
        ledger that was reset and kept only its tail.
        """
        raw: list[bytes] = []
        for index, original in enumerate(records, 1):
            record = dict(original)
            if renumber:
                record["seq"] = index
            record["previous_sha256"] = \
                campaign_evidence.freeze_check_chain(raw)[-1]
            raw.append((json.dumps(record, sort_keys=True) + "\n").encode())
        (self.root / campaign_evidence.FREEZE_CHECKS).write_bytes(
            b"".join(raw))

    def test_complete_live_directory_passes(self):
        result = self.check()
        self.assertTrue(result["passed"], result["problems"])
        self.assertEqual(result["stage_log"]["records"], 2)

    def test_collect_uses_sorted_ledgers_and_their_bytes(self):
        collection = campaign_evidence.collect(self.root)
        self.assertEqual([item["name"] for item in collection["ledgers"]],
                         ["alpha.jsonl", "beta.jsonl"])
        expected = "".join(
            (self.root / "ledgers" / name).read_text(encoding="utf-8")
            for name in ("alpha.jsonl", "beta.jsonl"))
        self.assertEqual(
            (self.root / campaign_evidence.STAGE_LOG).read_text(
                encoding="utf-8"), expected)

    def test_missing_live_record_fails(self):
        (self.root / "test-decision.json").unlink()
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("test-decision.json" in problem
                            for problem in result["problems"]))

    def test_docs_only_copy_is_not_the_live_campaign(self):
        copy = self.root / "docs" / "evidence"
        shutil.copytree(self.root, copy,
                        ignore=shutil.ignore_patterns("docs"))
        result = campaign_evidence.check(
            self.fixture.contract, copy,
            tool_sha256=self.fixture.tool["sha256"],
            tool_files=self.fixture.tool["files"])
        self.assertFalse(result["passed"])
        self.assertTrue(any("manifest_path" in problem or
                            "campaign directory" in problem
                            for problem in result["problems"]))

    def test_stage_log_that_is_not_the_ledger_concatenation_fails(self):
        path = self.root / campaign_evidence.STAGE_LOG
        lines = path.read_text(encoding="utf-8").splitlines()
        path.write_text("\n".join(reversed(lines)) + "\n", encoding="utf-8")
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("ledger concatenation" in problem
                            for problem in result["problems"]))

    def test_stage_log_without_a_live_attempt_fails(self):
        ledger = self.root / "ledgers" / "alpha.jsonl"
        record = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
        record["attempt"] = 9
        write_jsonl(ledger, [record])
        campaign_evidence.collect(self.root)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("no live stage attempt" in problem
                            for problem in result["problems"]))

    def test_formal_stage_with_a_different_tool_hash_fails(self):
        ledger = self.root / "ledgers" / "alpha.jsonl"
        record = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
        record.update({
            "formal": True,
            "provenance": {
                "agent_commit": "a" * 40, "agent_dirty": False,
                "tool_sha256": "d" * 64,
            },
        })
        write_jsonl(ledger, [record])
        campaign_evidence.collect(self.root)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("tool_sha256 differs from the freeze" in problem
                            for problem in result["problems"]))

    def test_verification_hash_mismatch_fails(self):
        path = self.root / "verification.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["selection_sha256"] = "0" * 64
        write_json(path, record)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("selection_sha256" in problem
                            for problem in result["problems"]))

    def test_freeze_with_a_different_tool_hash_fails(self):
        result = campaign_evidence.check(
            self.fixture.contract, self.root,
            tool_sha256="e" * 64, tool_files=self.fixture.tool["files"])
        self.assertFalse(result["passed"])
        self.assertTrue(any("tool content" in problem or
                            "tool_sha256" in problem
                            for problem in result["problems"]))

    def test_cli_collects_then_reports_a_tool_mismatch(self):
        output = self.root / "evidence-check.json"
        code = rsi_cli.main([
            "campaign-evidence", "--campaign",
            str(self.fixture.path), "--collect", "--output", str(output)])
        # The fixture freeze carries a synthetic tool hash while the CLI
        # checks the real checkout, so the mismatch is the point.
        self.assertEqual(code, kda.EXIT_EVIDENCE)
        result = json.loads(output.read_text(encoding="utf-8"))
        self.assertTrue(any("tool" in problem for problem in
                            result["problems"]))

    def test_freeze_check_retry_with_the_same_label_passes(self):
        first = self.add_freeze_check("alpha-run_001-build")
        second = self.add_freeze_check("alpha-run_001-build")
        self.assertEqual((first["seq"], second["seq"]), (1, 2))
        self.assertNotEqual(first["output"], second["output"])
        result = self.check()
        self.assertTrue(result["passed"], result["problems"])
        self.assertEqual(result["freeze_checks"]["records"], 2)
        self.assertEqual(result["freeze_checks"]["files"], 2)

    def test_missing_per_stage_freeze_check_file_fails(self):
        entry = self.add_freeze_check()
        (self.root / entry["output"]).unlink()
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("per-stage file is missing" in problem
                            for problem in result["problems"]))

    def test_duplicated_freeze_check_output_fails(self):
        entry = self.add_freeze_check()
        duplicate = dict(entry)
        duplicate["check_id"] = "duplicate"
        duplicate["label"] = "alpha-run_001-validate"
        campaign_evidence.append_freeze_check(
            self.root / campaign_evidence.FREEZE_CHECKS, duplicate)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("output is duplicated" in problem
                            for problem in result["problems"]))

    def test_reset_freeze_check_ledger_fails(self):
        self.add_freeze_check("alpha-run_001-build")
        second = self.add_freeze_check("alpha-run_001-validate")
        self.write_freeze_checks([second], renumber=False)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("append-only position" in problem
                            or "not named by the append-only ledger" in problem
                            for problem in result["problems"]))

    def test_rebuilt_freeze_check_entry_fails(self):
        entry = self.add_freeze_check()
        entry["reconstructed_from"] = "freeze-checks/first.json"
        self.write_freeze_checks([entry])
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("reconstructed_from" in problem
                            for problem in result["problems"]))

    def test_unledgered_freeze_check_file_fails(self):
        self.add_freeze_check()
        extra = self.root / campaign_evidence.FREEZE_CHECK_DIR / "extra.json"
        write_json(extra, {"label": "extra"})
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("not named by the append-only ledger" in problem
                            for problem in result["problems"]))

    def test_formal_stage_without_a_freeze_check_ledger_fails(self):
        ledger = self.root / "ledgers" / "alpha.jsonl"
        record = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
        record.update({
            "formal": True,
            "provenance": {
                "agent_commit": "a" * 40, "agent_dirty": False,
                "tool_sha256": "b" * 64,
            },
        })
        write_jsonl(ledger, [record])
        campaign_evidence.collect(self.root)
        result = self.check()
        self.assertFalse(result["passed"])
        self.assertTrue(any("no append-only freeze-check ledger" in problem
                            for problem in result["problems"]))

    def test_cli_appends_freeze_checks_without_resetting(self):
        ledger = self.root / campaign_evidence.FREEZE_CHECKS
        directory = self.root / campaign_evidence.FREEZE_CHECK_DIR
        freeze = self.root / "campaign-freeze.json"
        for _ in range(2):
            code = rsi_cli.main([
                "campaign-freeze-check", "--campaign",
                str(self.fixture.path), "--freeze", str(freeze),
                "--ledger", str(ledger), "--label", "alpha-run_001-build",
                "--output-dir", str(directory)])
            self.assertEqual(code, 0)
        _, entries = campaign_evidence.freeze_check_entries(ledger)
        self.assertEqual([entry["seq"] for entry in entries], [1, 2])
        self.assertEqual(len(list(directory.glob("*.json"))), 2)
        result = self.check()
        self.assertTrue(result["passed"], result["problems"])


class CliEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_cli_passes_with_the_real_tool_content(self):
        fixture = EvidenceFixture(self.root)
        tool = provenance.tool_hashes(Path(__file__).resolve().parents[2])
        fixture.build()
        freeze_path = self.root / "campaign-freeze.json"
        freeze = json.loads(freeze_path.read_text(encoding="utf-8"))
        freeze["tool_sha256"] = tool["sha256"]
        freeze["tool_files"] = dict(tool["files"])
        write_json(freeze_path, freeze)
        verification_path = self.root / "verification.json"
        verification = json.loads(verification_path.read_text(encoding="utf-8"))
        verification["freeze_sha256"] = sha(freeze_path)
        write_json(verification_path, verification)
        output = self.root / "evidence-check.json"
        code = rsi_cli.main([
            "campaign-evidence", "--campaign", str(fixture.path),
            "--collect", "--output", str(output)])
        self.assertEqual(code, 0, output.read_text(encoding="utf-8"))
        result = json.loads(output.read_text(encoding="utf-8"))
        self.assertTrue(result["passed"])


if __name__ == "__main__":
    unittest.main()
