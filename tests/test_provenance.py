"""Tests for the attempt provenance block.

No GPU is required. A temporary KDA-like root supplies the named prompt,
tool and evaluator files; one test uses a temporary git repository to check
the commit and dirty-state fields.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import provenance  # noqa: E402

HEX64 = re.compile(r"^[0-9a-f]{64}$")
HEX40 = re.compile(r"^[0-9a-f]{40}$")


def make_root(tmp: str) -> Path:
    root = Path(tmp)
    for name in (*provenance.PROMPT_FILES, *provenance.TOOL_FILES,
                 *provenance.EVALUATOR_FILES):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"content of {name}\n", encoding="utf-8")
    return root


def git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(root), "-c", "user.email=test@example.com",
         "-c", "user.name=test", *args],
        check=True, capture_output=True, text=True)


class ProvenanceTest(unittest.TestCase):
    def test_hashes_are_stable_and_content_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            first = provenance.collect(root)
            second = provenance.collect(root)
            self.assertEqual(first["prompt_sha256"], second["prompt_sha256"])
            self.assertEqual(first["tool_sha256"], second["tool_sha256"])
            self.assertEqual(first["evaluator_sha256"],
                             second["evaluator_sha256"])
            self.assertRegex(first["prompt_sha256"], HEX64)
            self.assertRegex(first["tool_sha256"], HEX64)
            self.assertRegex(first["evaluator_sha256"], HEX64)
            (root / "scripts/kda.py").write_text("changed\n", encoding="utf-8")
            changed = provenance.collect(root)
        self.assertNotEqual(first["tool_sha256"], changed["tool_sha256"])
        self.assertNotEqual(first["evaluator_sha256"],
                            changed["evaluator_sha256"])
        self.assertEqual(first["prompt_sha256"], changed["prompt_sha256"])

    def test_missing_file_is_recorded_not_raised(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            (root / "scripts/command_runner.py").unlink()
            record = provenance.collect(root)
        self.assertRegex(record["tool_sha256"], HEX64)
        self.assertIn("missing provenance file: scripts/command_runner.py",
                      record["errors"])

    def test_git_commit_and_dirty_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            git(root, "init", "-q")
            git(root, "add", "-A")
            git(root, "commit", "-qm", "init")
            clean = provenance.collect(root)
            (root / "scripts/kda.py").write_text("dirty\n", encoding="utf-8")
            dirty = provenance.collect(root)
        self.assertRegex(clean["agent_commit"], HEX40)
        self.assertFalse(clean["agent_dirty"])
        self.assertTrue(dirty["agent_dirty"])
        self.assertEqual(clean["agent_commit"], dirty["agent_commit"])

    def test_non_git_root_is_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            record = provenance.collect(root)
        self.assertIsNone(record["agent_commit"])
        self.assertIsNone(record["agent_dirty"])
        self.assertTrue(any("git rev-parse failed" in error
                            for error in record["errors"]))
        self.assertRegex(record["tool_sha256"], HEX64)

    def test_environment_snapshot_is_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            log_dir = root / "runs" / "run_001" / "benchmark_log"
            log_dir.mkdir(parents=True)
            snapshot = root / "runs" / "run_000" / "environment.json"
            snapshot.parent.mkdir(parents=True)
            snapshot.write_text(json.dumps({
                "chip": "C500",
                "device_count": 8,
                "sdk_version": "3.8.2.6",
                "compiler_version": "1.0.0",
                "versions": {"kmd": "2.4.0", "torch": "2.8.0"},
                "selected_device": {
                    "index": "6",
                    "pci_bus_id": "0000:3b:00.0",
                    "visibility": "CUDA_VISIBLE_DEVICES=6",
                    "uuid": "GPU-test",
                },
            }), encoding="utf-8")
            record = provenance.collect(root, log_dir=log_dir)
        self.assertRegex(record["environment_sha256"], HEX64)
        environment = record["environment"]
        self.assertEqual(environment["chip"], "C500")
        self.assertEqual(environment["driver"], "2.4.0")
        self.assertEqual(environment["torch"], "2.8.0")
        self.assertEqual(environment["selected_device"]["index"], "6")
        self.assertEqual(environment["selected_device"]["pci_bus_id"],
                         "0000:3b:00.0")

    def test_declared_evaluator_file_joins_the_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            reference = root / "reference.py"
            reference.write_text("reference v1\n", encoding="utf-8")
            first = provenance.collect(root, evaluator_files=["reference.py"],
                                       base_dir=root)
            reference.write_text("reference v2\n", encoding="utf-8")
            second = provenance.collect(root, evaluator_files=["reference.py"],
                                        base_dir=root)
        self.assertIn("reference.py", first["evaluator_files"])
        self.assertRegex(first["evaluator_sha256"], HEX64)
        self.assertNotEqual(first["evaluator_sha256"],
                            second["evaluator_sha256"])

    def test_tool_files_are_git_tracked_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scripts").mkdir()
            (root / "scripts" / "tool.py").write_text("tracked\n",
                                                      encoding="utf-8")
            git(root, "init", "-q")
            git(root, "add", "scripts/tool.py")
            git(root, "commit", "-qm", "init")
            (root / "scripts" / "scratch.py").write_text("untracked\n",
                                                          encoding="utf-8")
            files = provenance._tool_files(root)
        self.assertIn("scripts/tool.py", files)
        self.assertNotIn("scripts/scratch.py", files)

    def test_missing_declared_evaluator_file_is_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            record = provenance.collect(root, evaluator_files=["missing.py"],
                                        base_dir=root)
        self.assertIn("missing evaluator file: missing.py", record["errors"])


if __name__ == "__main__":
    unittest.main()
