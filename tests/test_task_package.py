"""Tests for the harness-owned task package and evaluator boundary."""

from __future__ import annotations

import hashlib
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
import task_package  # noqa: E402


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_package(root: Path) -> dict:
    package = root / "package"
    workspace = root / "work"
    (package / "eval").mkdir(parents=True)
    workspace.mkdir()
    task = package / "task.yaml"
    task.write_text(
        "kernel:\n"
        "  workloads:\n"
        "    - name: main\n"
        "    - name: guard\n"
        "benchmark:\n"
        "  ab_frozen:\n"
        "    aa_thresholds_pct: {main: 3.0, guard: 3.0}\n"
        "    abba_groups: 8\n"
        "    burst_target_ms: 2.5\n"
        "    window_floor_ms: 2.0\n"
        "promotion:\n"
        "  lambda: 1.0\n"
        "  tie_pct: 0.5\n"
        "  broken_fraction_max: 0.34\n"
        "  min_official_workloads: 2\n"
        "  guard_weights: {main: 1.0, guard: 0.5, held: 0.0}\n",
        encoding="utf-8")
    evaluator = package / "eval" / "reference.py"
    evaluator.write_text("pass\n", encoding="utf-8")
    held = package / "held_out.json"
    held.write_text(
        json.dumps({"workloads": [
            {"name": "held", "aa_threshold_pct": 3.0}]}),
        encoding="utf-8")
    manifest = {
        "package_id": "pkg-test",
        "task_yaml": "task.yaml",
        "task_yaml_sha256": sha(task),
        "evaluator_files": {"eval/reference.py": sha(evaluator)},
        "held_out": "held_out.json",
        "held_out_sha256": sha(held),
        "allowlist": ["src/", "scripts/build.sh", "runs/", "docs/",
                      "STATUS.md", "KDA_ISSUES.md"],
    }
    (package / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
    (workspace / "task.yaml").write_text("read-only\n", encoding="utf-8")
    (workspace / "scripts").mkdir()
    (workspace / "scripts" / "build.sh").write_text("old\n", encoding="utf-8")
    return {"package": package, "workspace": workspace, "manifest": manifest}


def write_v27_package(root: Path) -> dict:
    package = root / "package"
    workspace = root / "work"
    (package / "eval").mkdir(parents=True)
    workspace.mkdir()
    task = package / "task.yaml"
    task.write_text(
        "kernel:\n"
        "  workloads:\n"
        "    - name: main\n"
        "    - name: guard\n"
        "benchmark:\n"
        "  ab_frozen:\n"
        "    aa_thresholds_pct: {main: 3.0, guard: 3.0}\n"
        "    abba_groups: 8\n"
        "    burst_target_ms: 2.5\n"
        "    window_floor_ms: 2.0\n"
        "promotion:\n"
        "  rule: per_shape_floor/1\n"
        "  regression_floor_pct: -0.5\n"
        "  win_floor_pct: 0.5\n"
        "  aa_validity_pct: 1.0\n",
        encoding="utf-8")
    evaluator = package / "eval" / "reference.py"
    evaluator.write_text("pass\n", encoding="utf-8")
    held = package / "held_out.json"
    held.write_text(
        json.dumps({"workloads": [
            {"name": "held", "aa_threshold_pct": 3.0}]}),
        encoding="utf-8")
    manifest = {
        "package_id": "pkg-test-v27",
        "task_yaml": "task.yaml",
        "task_yaml_sha256": sha(task),
        "evaluator_files": {"eval/reference.py": sha(evaluator)},
        "held_out": "held_out.json",
        "held_out_sha256": sha(held),
        "allowlist": ["src/", "scripts/build.sh", "runs/", "docs/",
                      "STATUS.md", "KDA_ISSUES.md"],
    }
    (package / "package.json").write_text(json.dumps(manifest), encoding="utf-8")
    (workspace / "task.yaml").write_text("read-only\n", encoding="utf-8")
    (workspace / "scripts").mkdir()
    (workspace / "scripts" / "build.sh").write_text("old\n", encoding="utf-8")
    return {"package": package, "workspace": workspace, "manifest": manifest}


class TaskPackageTest(unittest.TestCase):
    def test_load_reads_frozen_contract_and_held_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_package(Path(tmp))
            contract = task_package.load(paths["package"], paths["workspace"])
        self.assertEqual(contract["expected_workloads"], ["main", "guard", "held"])
        self.assertEqual(contract["aa_thresholds_pct"]["held"], 3.0)
        self.assertEqual(contract["ab_frozen"]["abba_groups"], 8)
        self.assertTrue(contract["held_out"].endswith("held_out.json"))
        self.assertEqual(contract["promotion"]["lambda"], 1.0)
        self.assertEqual(contract["promotion"]["guard_weights"]["main"], 1.0)
        self.assertEqual(len(contract["manifest_sha256"]), 64)
        self.assertEqual(len(contract["held_out_sha256"]), 64)
        self.assertIn("eval/reference.py", contract["evaluator_hashes"])

    def _rewrite_task(self, paths: dict, old: str, new: str) -> None:
        task = paths["package"] / "task.yaml"
        text = task.read_text(encoding="utf-8")
        self.assertIn(old, text)
        task.write_text(text.replace(old, new), encoding="utf-8")
        paths["manifest"]["task_yaml_sha256"] = sha(task)
        (paths["package"] / "package.json").write_text(
            json.dumps(paths["manifest"]), encoding="utf-8")

    def test_promotion_lambda_below_one_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_package(Path(tmp))
            self._rewrite_task(paths, "  lambda: 1.0\n", "  lambda: 0.5\n")
            with self.assertRaises(task_package.PackageError):
                task_package.load(paths["package"], paths["workspace"])

    def test_promotion_minimum_above_official_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_package(Path(tmp))
            self._rewrite_task(paths, "  min_official_workloads: 2\n",
                               "  min_official_workloads: 5\n")
            with self.assertRaises(task_package.PackageError):
                task_package.load(paths["package"], paths["workspace"])

    def test_promotion_unknown_guard_weight_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_package(Path(tmp))
            self._rewrite_task(
                paths,
                "guard_weights: {main: 1.0, guard: 0.5, held: 0.0}",
                "guard_weights: {main: 1.0, guard: 0.5, nope: 1.0}")
            with self.assertRaises(task_package.PackageError):
                task_package.load(paths["package"], paths["workspace"])

    def test_v27_rule_loads_its_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_v27_package(Path(tmp))
            contract = task_package.load(paths["package"], paths["workspace"])
        self.assertEqual(contract["promotion"]["rule"], "per_shape_floor/1")
        self.assertEqual(contract["promotion"]["regression_floor_pct"], -0.5)
        self.assertEqual(contract["promotion"]["win_floor_pct"], 0.5)
        self.assertEqual(contract["promotion"]["aa_validity_pct"], 1.0)
        self.assertEqual(
            contract["expected_workloads"], ["main", "guard", "held"])

    def test_v27_missing_regression_floor_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_v27_package(Path(tmp))
            self._rewrite_task(
                paths, "  regression_floor_pct: -0.5\n", "")
            with self.assertRaises(task_package.PackageError):
                task_package.load(paths["package"], paths["workspace"])

    def test_v27_weakened_regression_floor_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_v27_package(Path(tmp))
            self._rewrite_task(
                paths, "  regression_floor_pct: -0.5\n",
                "  regression_floor_pct: -1.0\n")
            with self.assertRaises(task_package.PackageError):
                task_package.load(paths["package"], paths["workspace"])

    def test_package_inside_workspace_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_package(Path(tmp))
            inside = paths["workspace"] / "package"
            inside.mkdir()
            (inside / "package.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(task_package.PackageError):
                task_package.load(inside, paths["workspace"])

    def test_evaluator_hash_change_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_package(Path(tmp))
            (paths["package"] / "eval" / "reference.py").write_text(
                "changed\n", encoding="utf-8")
            with self.assertRaises(task_package.PackageError):
                task_package.load(paths["package"], paths["workspace"])

    def test_workspace_allowlist(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_package(Path(tmp))
            ws = paths["workspace"]
            baseline = {
                "files": {
                    "task.yaml": sha(ws / "task.yaml"),
                    "scripts/build.sh": sha(ws / "scripts" / "build.sh"),
                }
            }
            manifest = Path(tmp) / "baseline.json"
            manifest.write_text(json.dumps(baseline), encoding="utf-8")
            self.assertEqual(task_package.check_workspace(
                ws, manifest, paths["manifest"]["allowlist"]), [])
            (ws / "scripts" / "build.sh").write_text("new\n", encoding="utf-8")
            self.assertEqual(task_package.check_workspace(
                ws, manifest, paths["manifest"]["allowlist"]), [])
            (ws / "task.yaml").write_text("changed\n", encoding="utf-8")
            problems = task_package.check_workspace(
                ws, manifest, paths["manifest"]["allowlist"])
            self.assertTrue(any("task.yaml" in p for p in problems))
            (ws / "reference.py").write_text("cheat\n", encoding="utf-8")
            problems = task_package.check_workspace(
                ws, manifest, paths["manifest"]["allowlist"])
            self.assertTrue(any("reference.py" in p for p in problems))


class TaskPackageCliTest(unittest.TestCase):
    def _backend(self):
        backend = MagicMock()
        backend.prepare_env.return_value = dict(os.environ)
        return backend

    def test_package_env_and_external_ledger(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = write_package(root)
            ws = paths["workspace"]
            baseline = Path(tmp) / "baseline.json"
            baseline.write_text(json.dumps({"files": {
                "task.yaml": sha(ws / "task.yaml"),
                "scripts/build.sh": sha(ws / "scripts" / "build.sh"),
            }}), encoding="utf-8")
            ledger = Path(tmp) / "external" / "attempts.jsonl"
            output = ws / "runs" / "package.txt"
            argv = [
                "run", "--stage", "validate",
                "--cwd", str(ws), "--log-dir", str(ws / "runs" / "run_001" / "validate"),
                "--task-package", str(paths["package"]),
                "--workspace-manifest", str(baseline),
                "--ledger", str(ledger),
                "--", "bash", "-c",
                f'printf "%s" "$KDA_TASK_PACKAGE" > "{output}"',
            ]
            with patch.object(stage_runner, "get_backend", return_value=self._backend()):
                code = kda.main(argv)
            self.assertEqual(code, 0)
            self.assertEqual(output.read_text(), str(paths["package"].resolve()))
            entry = json.loads(ledger.read_text().splitlines()[-1])
            self.assertEqual(entry["task_package"]["package_id"], "pkg-test")
            self.assertEqual(entry["exit_code"], 0)
            self.assertEqual(entry["run_id"], "run_001")
            self.assertFalse(entry["formal"])
            self.assertEqual(entry["task_package"]["task_yaml_sha256"],
                             paths["manifest"]["task_yaml_sha256"])
            self.assertIn("eval/reference.py",
                          entry["task_package"]["evaluator_hashes"])
            self.assertEqual(len(entry["task_package"]["manifest_sha256"]), 64)
            self.assertEqual(len(entry["task_package"]["held_out_sha256"]), 64)

    def test_check_workspace_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = write_package(Path(tmp))
            ws = paths["workspace"]
            baseline = Path(tmp) / "baseline.json"
            baseline.write_text(json.dumps({"files": {
                "task.yaml": sha(ws / "task.yaml"),
                "scripts/build.sh": sha(ws / "scripts" / "build.sh"),
            }}), encoding="utf-8")
            output = Path(tmp) / "check.json"
            argv = [
                "check-workspace",
                "--task-package", str(paths["package"]),
                "--workspace", str(ws),
                "--workspace-manifest", str(baseline),
                "--output", str(output),
            ]
            self.assertEqual(kda.main(argv), 0)
            self.assertTrue(json.loads(output.read_text())["passed"])
            (ws / "reference.py").write_text("cheat\n", encoding="utf-8")
            self.assertEqual(kda.main(argv), 5)
            result = json.loads(output.read_text())
            self.assertFalse(result["passed"])
            self.assertTrue(any("reference.py" in v
                                for v in result["violations"]))

    def test_require_correctness_false_blocks_before_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            correctness = root / "correctness.json"
            correctness.write_text('{"pass": false}', encoding="utf-8")
            argv = [
                "run", "--stage", "benchmark",
                "--log-dir", str(root / "logs"),
                "--require-correctness", str(correctness),
                "--", "bash", "-c", "true",
            ]
            with patch.object(stage_runner, "get_backend", return_value=self._backend()):
                code = kda.main(argv)
            self.assertEqual(code, 5)
            self.assertFalse((root / "logs" / "command.json").exists())


if __name__ == "__main__":
    unittest.main()
