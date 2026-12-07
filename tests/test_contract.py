"""Consistency lint for the canonical task contract and its checklists.

The contract is prose, so the guard is a set of required tokens, not a YAML
schema. It must keep naming every evidence field, stage command, gate and stop
condition the KDA stages depend on. The checklists are short operational views
and must stay linked and operator-neutral.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "prompts" / "task-workspace.md"
CHECKLIST_DIR = ROOT / "prompts" / "checklists"
CHECKLISTS = ("task-modeling", "retrieval", "diagnosis", "benchmark",
              "recovery")

REQUIRED_EVIDENCE = (
    "manifest.json", "source.sha256", "binary.sha256", "runner",
    "correctness.json", "benchmark.json", "candidates.jsonl", "benchmark.csv",
    "attempts.jsonl", "environment.json", "candidate.txt",
    "evidence_check.json", "artifacts.json", "command.json",
)

REQUIRED_SCHEMA_FIELDS = (
    "run_id", "candidate_id", "source_sha256", "binary_sha256",
    "correctness_binary_sha256", "aa_measured_pct", "aa_threshold_pct",
    "window_ms", "baseline_window_ms", "burst", "burst_candidate_min",
    "burst_baseline_min", "clock_before_mhz", "clock_after_mhz",
    "normalized_margin", "tolerance_basis", "baseline_class", "pci_bus_id",
    "negatives", "invariants", "device",
)

REQUIRED_COMMANDS = (
    "kda.py probe", "kda.py run", "kda.py clock", "profile --platform metax",
    "check-diagnosis", "--stage build", "--stage validate",
    "--stage benchmark", "--check-benchmark", "--window-floor-ms",
    "--expect-json", "--artifact", "--task-package", "--workspace-manifest",
    "--ledger", "--require-correctness", "--log-dir", "--device",
    "--timeout",
)

REQUIRED_GATES = (
    "run_000", "run_001", "run_dev", "require_kda_stage", "KDA_STAGE",
    "KDA_LOG_DIR", "KDA_ROOT", "KDA_TASK_PACKAGE", "KDA_WORKSPACE",
    "stop_conditions", "time_budget_min", "blocker_min", "on_blocker",
    "never widen",
)

REQUIRED_DIAGNOSIS = (
    "diagnosis.json", "diagnosis_check.json", "observed", "hypothesis",
    "next_experiments", "evidence_refs", "scope", "mx-smi", "mctracer",
    "mxprof",
)

OPERATOR_NAMES = ("mctlass", "mcoplib", "mcflashinfer", "tileops", "flashmla",
                  "rmsnorm", "softmax", "cumprod", "gemm", "moe", "attention")
BRANCH_MARKERS = ("if operator", "per-operator skill", "per-operator branch",
                  "operator-specific", "skill tree", "prompts/operators",
                  "second workflow", "operator branch")


def prompt_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class ContractTest(unittest.TestCase):
    def test_contract_keeps_required_evidence_and_schema_tokens(self):
        text = prompt_text(CONTRACT)
        for token in REQUIRED_EVIDENCE + REQUIRED_SCHEMA_FIELDS:
            self.assertTrue(token in text, token)

    def test_contract_keeps_required_commands_and_gates(self):
        text = prompt_text(CONTRACT)
        for token in REQUIRED_COMMANDS + REQUIRED_GATES:
            self.assertTrue(token in text, token)

    def test_contract_keeps_the_checked_diagnosis_binding(self):
        text = prompt_text(CONTRACT)
        for token in REQUIRED_DIAGNOSIS:
            self.assertTrue(token in text, token)

    def test_contract_has_the_canonical_size_and_checklist_index(self):
        lines = prompt_text(CONTRACT).splitlines()
        self.assertLessEqual(len(lines), 660,
                             "the canonical contract is growing back into prose")
        text = "\n".join(lines)
        for name in CHECKLISTS:
            self.assertIn(f"checklists/{name}.md", text, name)

    def test_every_checklist_exists_and_is_short(self):
        for name in CHECKLISTS:
            path = CHECKLIST_DIR / f"{name}.md"
            self.assertTrue(path.is_file(), name)
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(lines), 40, f"{name} is not a checklist")
            self.assertTrue(lines[0].startswith("# Checklist:"), name)

    def test_prompts_stay_operator_neutral(self):
        paths = [CONTRACT, *(CHECKLIST_DIR / f"{name}.md"
                             for name in CHECKLISTS)]
        for path in paths:
            text = prompt_text(path).lower()
            for name in OPERATOR_NAMES:
                self.assertFalse(name in text, f"{path.name}: {name}")
            for marker in BRANCH_MARKERS:
                self.assertFalse(marker in text, f"{path.name}: {marker}")

    def test_contract_has_no_operator_sections(self):
        for line in prompt_text(CONTRACT).splitlines():
            if line.startswith("#"):
                lowered = line.lower()
                for name in OPERATOR_NAMES:
                    self.assertFalse(name in lowered, line)


if __name__ == "__main__":
    unittest.main()
