"""Tests for the build-concurrency and reproducibility guard.

No GPU is required. The compiler scan is driven by a fake /proc tree (and one
real short-lived process for the CLI busy path); the reproducibility check
runs a trivial rebuild command.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import build_guard  # noqa: E402
import kda  # noqa: E402


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_proc(root: Path, pid: int, comm: str, cwd: Path | None = None,
               argv: str = "", state: str = "S") -> None:
    entry = root / str(pid)
    entry.mkdir(parents=True)
    (entry / "comm").write_text(comm + "\n", encoding="utf-8")
    (entry / "stat").write_text(
        f"{pid} ({comm}) {state} 1 {pid} {pid} 0 -1 0\n", encoding="utf-8")
    (entry / "cmdline").write_bytes(
        (argv or comm).replace(" ", "\0").encode() + b"\0")
    if cwd is not None:
        os.symlink(cwd, entry / "cwd")


def make_build(workspace: Path) -> dict:
    src = workspace / "src" / "runner.cu"
    src.parent.mkdir(parents=True)
    src.write_bytes(b"kernel source\n")
    build = workspace / "runs" / "run_001" / "build"
    build.mkdir(parents=True)
    binary = b"compiled binary\n"
    (build / "runner").write_bytes(binary)
    source_sha = sha(b"declared source identity")
    binary_sha = sha(binary)
    manifest = {
        "run_id": "run_001",
        "candidate_id": "candidate_001",
        "source_files": {"src/runner.cu": sha(b"kernel source\n")},
        "source_sha256": source_sha,
        "binary_sha256": binary_sha,
    }
    (build / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (build / "source.sha256").write_text(source_sha + "\n", encoding="utf-8")
    (build / "binary.sha256").write_text(binary_sha + "\n", encoding="utf-8")
    return {"build": build, "manifest": build / "manifest.json",
            "source_sha": source_sha, "binary_sha": binary_sha,
            "artifacts": [str(build / "source.sha256"),
                          str(build / "binary.sha256"),
                          str(build / "runner")]}


class ScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.proc = self.tmp / "proc"
        self.proc.mkdir()
        self.workspace = self.tmp / "ws"
        self.workspace.mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_absent_compiler_is_clear(self):
        write_proc(self.proc, 100, "python3")
        scan = build_guard.scan_compilers(self.workspace,
                                          proc_root=self.proc)
        self.assertTrue(scan["clear"])
        self.assertEqual(scan["toolchain"], [])
        self.assertEqual(scan["workspace_builds"], [])

    def test_toolchain_compiler_is_contention_anywhere(self):
        elsewhere = self.tmp / "other"
        elsewhere.mkdir()
        write_proc(self.proc, 101, "cucc", cwd=elsewhere,
                   argv="cucc -x maca src.cu")
        scan = build_guard.scan_compilers(self.workspace,
                                          proc_root=self.proc)
        self.assertFalse(scan["clear"])
        self.assertEqual([item["pid"] for item in scan["toolchain"]], [101])
        self.assertEqual(scan["workspace_builds"], [])

    def test_generic_builder_counts_only_in_the_workspace(self):
        write_proc(self.proc, 102, "make", cwd=self.workspace)
        write_proc(self.proc, 103, "make", cwd=self.tmp)
        scan = build_guard.scan_compilers(self.workspace,
                                          proc_root=self.proc)
        self.assertFalse(scan["clear"])
        self.assertEqual([item["pid"] for item in scan["workspace_builds"]],
                         [102])
        self.assertEqual(scan["toolchain"], [])

    def test_excluded_pid_and_zombie_are_ignored(self):
        write_proc(self.proc, 104, "cucc", state="Z")
        write_proc(self.proc, 105, "cucc")
        scan = build_guard.scan_compilers(
            self.workspace, proc_root=self.proc, exclude_pids={105})
        self.assertTrue(scan["clear"])

    def test_wait_for_idle_returns_after_the_deadline(self):
        write_proc(self.proc, 106, "cucc")
        scan = build_guard.wait_for_idle(
            self.workspace, wait_seconds=0.05, poll_seconds=0.01,
            proc_root=self.proc)
        self.assertFalse(scan["clear"])
        self.assertGreaterEqual(scan["waited_s"], 0.05)


class VerifyBuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.fixture = make_build(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_valid_manifest_passes(self):
        result = build_guard.verify_build(
            self.tmp, self.fixture["manifest"], self.fixture["artifacts"],
            base_dir=self.tmp)
        self.assertTrue(result["passed"], result["problems"])
        self.assertEqual(result["source_sha256"],
                         self.fixture["source_sha"])
        self.assertEqual(result["binary_sha256"],
                         self.fixture["binary_sha"])

    def test_changed_source_file_fails(self):
        (self.tmp / "src" / "runner.cu").write_bytes(b"edited\n")
        result = build_guard.verify_build(
            self.tmp, self.fixture["manifest"], self.fixture["artifacts"],
            base_dir=self.tmp)
        self.assertFalse(result["passed"])
        self.assertTrue(any("source file changed" in problem
                            for problem in result["problems"]))

    def test_wrong_binary_artifact_fails(self):
        (self.fixture["build"] / "runner").write_bytes(b"outlier\n")
        result = build_guard.verify_build(
            self.tmp, self.fixture["manifest"], self.fixture["artifacts"],
            base_dir=self.tmp)
        self.assertFalse(result["passed"])

    def test_missing_manifest_fails(self):
        result = build_guard.verify_build(
            self.tmp, self.tmp / "missing.json", [])
        self.assertFalse(result["passed"])
        self.assertTrue(any("missing" in problem
                            for problem in result["problems"]))

    def test_unreadable_manifest_fails(self):
        self.fixture["manifest"].write_text("not json", encoding="utf-8")
        result = build_guard.verify_build(self.tmp, self.fixture["manifest"])
        self.assertFalse(result["passed"])


class IdleRebuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.fixture = make_build(self.tmp)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_matching_rebuild_is_reproducible(self):
        command = ["bash", "-c",
                   "printf 'compiled binary\\n' > runs/run_001/build/runner"]
        result = build_guard.idle_rebuild(
            command, workspace=self.tmp, build_dir=self.fixture["build"],
            manifest_path=self.fixture["manifest"],
            artifacts=self.fixture["artifacts"], base_dir=self.tmp,
            env=dict(os.environ))
        self.assertTrue(result["matched"], result["problems"])
        self.assertTrue(result["restored"])
        self.assertEqual(result["rebuilt_binary_sha256"],
                         self.fixture["binary_sha"])

    def test_mismatching_rebuild_fails_and_restores_the_formal_build(self):
        command = ["bash", "-c",
                   "printf 'outlier binary\\n' > runs/run_001/build/runner"]
        result = build_guard.idle_rebuild(
            command, workspace=self.tmp, build_dir=self.fixture["build"],
            manifest_path=self.fixture["manifest"],
            artifacts=self.fixture["artifacts"], base_dir=self.tmp,
            env=dict(os.environ))
        self.assertFalse(result["matched"])
        self.assertTrue(any("binary hash differs" in problem
                            for problem in result["problems"]))
        self.assertEqual(
            (self.fixture["build"] / "runner").read_bytes(),
            b"compiled binary\n")

    def test_rebuild_created_files_are_removed(self):
        command = ["bash", "-c",
                   "printf 'compiled binary\\n' > runs/run_001/build/runner; "
                   "printf 'scratch\\n' > runs/run_001/build/scratch.txt"]
        result = build_guard.idle_rebuild(
            command, workspace=self.tmp, build_dir=self.fixture["build"],
            manifest_path=self.fixture["manifest"],
            artifacts=self.fixture["artifacts"], base_dir=self.tmp,
            env=dict(os.environ))
        self.assertTrue(result["matched"], result["problems"])
        self.assertFalse((self.fixture["build"] / "scratch.txt").exists())

    def test_rebuild_exit_code_failure_is_recorded(self):
        command = ["bash", "-c", "exit 7"]
        result = build_guard.idle_rebuild(
            command, workspace=self.tmp, build_dir=self.fixture["build"],
            manifest_path=self.fixture["manifest"],
            artifacts=self.fixture["artifacts"], base_dir=self.tmp,
            env=dict(os.environ))
        self.assertFalse(result["matched"])
        self.assertEqual(result["exit_code"], 7)
        self.assertTrue(any("exited 7" in problem
                            for problem in result["problems"]))


class CombineTest(unittest.TestCase):
    def test_busy_pre_phase_fails_the_record(self):
        record = build_guard.combine(
            {"pre": {"phase": "pre", "clear": False, "passed": False,
                     "toolchain": [{"pid": 1}], "workspace_builds": []}},
            workspace="/tmp/ws", command=["bash", "build.sh"])
        self.assertFalse(record["passed"])
        self.assertEqual(record["schema"], build_guard.SCHEMA)


class CliBuildGuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.workspace = self.tmp / "ws"
        self.fixture = make_build(self.workspace)
        self.log_dir = self.workspace / "runs" / "run_001" / "build"
        self.build_script = self.tmp / "build.sh"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _script(self, content: bytes = b"compiled binary\n") -> Path:
        manifest = json.dumps({
            "run_id": "run_001",
            "candidate_id": "candidate_001",
            "source_files": {"src/runner.cu": sha(b"kernel source\n")},
            "source_sha256": self.fixture["source_sha"],
            "binary_sha256": self.fixture["binary_sha"],
        })
        self.build_script.write_text(
            "set -e\n"
            "printf 'compiled binary\\n' > runs/run_001/build/runner\n"
            f"printf '%s\\n' {self.fixture['binary_sha']} > "
            "runs/run_001/build/binary.sha256\n"
            f"printf '%s\\n' {self.fixture['source_sha']} > "
            "runs/run_001/build/source.sha256\n"
            f"printf '%s\\n' '{manifest}' > "
            "runs/run_001/build/manifest.json\n",
            encoding="utf-8")
        return self.build_script

    def test_cli_guarded_build_passes_with_idle_rebuild(self):
        script = self._script()
        code = kda.main([
            "run", "--stage", "build", "--log-dir", str(self.log_dir),
            "--cwd", str(self.workspace), "--build-guard",
            "--build-guard-idle-rebuild",
            "--expect-json", "runs/run_001/build/manifest.json",
            "--artifact", "runs/run_001/build/source.sha256",
            "--artifact", "runs/run_001/build/binary.sha256",
            "--artifact", "runs/run_001/build/runner",
            "--", "bash", str(script)])
        self.assertEqual(code, 0)
        record = json.loads(
            (self.log_dir / "build_guard.json").read_text(encoding="utf-8"))
        self.assertTrue(record["passed"], record["problems"])
        self.assertEqual(sorted(record["phases"]),
                         ["post", "pre", "rebuild"])
        self.assertTrue(record["phases"]["rebuild"]["matched"])

    def test_cli_busy_compiler_fails_before_the_build(self):
        fake = self.tmp / "cucc"
        shutil.copy2(shutil.which("sleep"), fake)
        process = subprocess.Popen([str(fake), "5"])
        script = self._script()
        try:
            code = kda.main([
                "run", "--stage", "build", "--log-dir", str(self.log_dir),
                "--cwd", str(self.workspace), "--build-guard",
                "--expect-json", "runs/run_001/build/manifest.json",
                "--artifact", "runs/run_001/build/runner",
                "--", "bash", str(script)])
        finally:
            process.terminate()
            process.wait(timeout=10)
        self.assertEqual(code, kda.EXIT_ENV)
        record = json.loads(
            (self.log_dir / "build_guard.json").read_text(encoding="utf-8"))
        self.assertFalse(record["passed"])
        self.assertFalse(record["phases"]["pre"]["clear"])

    def test_cli_post_mismatch_fails_the_stage(self):
        script = self._script()
        script.write_text(
            script.read_text().replace(
                "printf 'compiled binary\\n' > runs/run_001/build/runner",
                "printf 'outlier\\n' > runs/run_001/build/runner"),
            encoding="utf-8")
        code = kda.main([
            "run", "--stage", "build", "--log-dir", str(self.log_dir),
            "--cwd", str(self.workspace), "--build-guard",
            "--expect-json", "runs/run_001/build/manifest.json",
            "--artifact", "runs/run_001/build/source.sha256",
            "--artifact", "runs/run_001/build/binary.sha256",
            "--artifact", "runs/run_001/build/runner",
            "--", "bash", str(script)])
        self.assertEqual(code, kda.EXIT_EVIDENCE)
        record = json.loads(
            (self.log_dir / "build_guard.json").read_text(encoding="utf-8"))
        self.assertFalse(record["passed"])


class ReplayPolicyTest(unittest.TestCase):
    def test_modes_are_declared(self):
        self.assertEqual(build_guard.replay_policy("required"),
                         {"mode": "required", "reason": None})
        self.assertEqual(build_guard.replay_policy("optional"),
                         {"mode": "optional", "reason": None})
        self.assertEqual(
            build_guard.replay_policy("not_required", "helper build"),
            {"mode": "not_required", "reason": "helper build"})

    def test_not_required_needs_a_reason(self):
        with self.assertRaises(build_guard.BuildGuardError):
            build_guard.replay_policy("not_required")
        with self.assertRaises(build_guard.BuildGuardError):
            build_guard.replay_policy("not_required", "  ")

    def test_a_reason_applies_only_to_not_required(self):
        with self.assertRaises(build_guard.BuildGuardError):
            build_guard.replay_policy("required", "why")

    def test_combine_records_the_policy(self):
        replay = build_guard.replay_policy("not_required", "helper build")
        determinism = {
            "path": "/tmp/probe.json", "sha256": "a" * 64,
            "state": "nondeterministic",
            "retry_policy": {"max_attempts": 6,
                             "identity_check": "pre_post"},
            "compiler": {"name": "cucc", "found": True},
        }
        record = build_guard.combine(
            {"pre": {"phase": "pre", "clear": True, "passed": True}},
            workspace="/tmp/ws", command=["bash", "build.sh"], replay=replay,
            determinism=determinism)
        self.assertEqual(record["replay"], replay)
        self.assertEqual(record["determinism"], determinism)
        self.assertTrue(record["passed"])

    def test_not_required_without_determinism_is_rejected(self):
        replay = build_guard.replay_policy("not_required", "helper build")
        record = build_guard.combine(
            {"pre": {"phase": "pre", "clear": True, "passed": True}},
            workspace="/tmp/ws", command=["bash", "build.sh"], replay=replay)
        self.assertFalse(record["passed"])
        self.assertTrue(any("determinism probe" in problem
                            for problem in record["problems"]))

    def test_deterministic_probe_cannot_excuse_a_skip(self):
        replay = build_guard.replay_policy("not_required", "helper build")
        record = build_guard.combine(
            {"pre": {"phase": "pre", "clear": True, "passed": True}},
            workspace="/tmp/ws", command=["bash", "build.sh"], replay=replay,
            determinism={"path": "/tmp/probe.json", "sha256": "a" * 64,
                         "state": "deterministic", "retry_policy": None,
                         "compiler": {"name": "cucc", "found": True}})
        self.assertFalse(record["passed"])
        self.assertTrue(any("nondeterministic" in problem
                            for problem in record["problems"]))


class CliReplayPolicyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.workspace = self.tmp / "ws"
        self.fixture = make_build(self.workspace)
        self.log_dir = self.workspace / "runs" / "run_001" / "build"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _script(self) -> Path:
        script = self.tmp / "build.sh"
        manifest = json.dumps({
            "run_id": "run_001",
            "candidate_id": "candidate_001",
            "source_files": {"src/runner.cu": sha(b"kernel source\n")},
            "source_sha256": self.fixture["source_sha"],
            "binary_sha256": self.fixture["binary_sha"],
        })
        script.write_text(
            "set -e\n"
            "printf 'compiled binary\\n' > runs/run_001/build/runner\n"
            f"printf '%s\\n' {self.fixture['binary_sha']} > "
            "runs/run_001/build/binary.sha256\n"
            f"printf '%s\\n' {self.fixture['source_sha']} > "
            "runs/run_001/build/source.sha256\n"
            f"printf '%s\\n' '{manifest}' > "
            "runs/run_001/build/manifest.json\n",
            encoding="utf-8")
        return script

    def _determinism_record(self, state: str = "nondeterministic",
                            retry: dict | None = None) -> Path:
        if retry is None:
            retry = {"max_attempts": 2, "identity_check": "pre_post"}
        path = self.tmp / "probe.json"
        path.write_text(json.dumps({
            "schema": "kda-build-determinism/1",
            "state": state,
            "compiler": {"name": "cucc", "found": True},
            "retry_policy": retry,
        }), encoding="utf-8")
        return path

    def test_cli_declares_a_non_lineage_replay_skip(self):
        probe = self._determinism_record()
        code = kda.main([
            "run", "--stage", "build", "--log-dir", str(self.log_dir),
            "--cwd", str(self.workspace), "--build-guard",
            "--build-guard-replay-not-required", "all-arm helper build",
            "--build-guard-determinism", str(probe),
            "--expect-json", "runs/run_001/build/manifest.json",
            "--artifact", "runs/run_001/build/source.sha256",
            "--artifact", "runs/run_001/build/binary.sha256",
            "--artifact", "runs/run_001/build/runner",
            "--", "bash", str(self._script())])
        self.assertEqual(code, 0)
        record = json.loads(
            (self.log_dir / "build_guard.json").read_text(encoding="utf-8"))
        self.assertTrue(record["passed"], record["problems"])
        self.assertEqual(record["replay"],
                         {"mode": "not_required",
                          "reason": "all-arm helper build"})
        self.assertEqual(record["determinism"]["state"], "nondeterministic")
        self.assertEqual(record["determinism"]["retry_policy"],
                         {"max_attempts": 2, "identity_check": "pre_post"})
        self.assertEqual(sorted(record["phases"]), ["post", "pre"])

    def test_cli_replay_skip_without_probe_is_rejected(self):
        code = kda.main([
            "run", "--stage", "build", "--log-dir", str(self.log_dir),
            "--cwd", str(self.workspace), "--build-guard",
            "--build-guard-replay-not-required", "all-arm helper build",
            "--expect-json", "runs/run_001/build/manifest.json",
            "--artifact", "runs/run_001/build/runner",
            "--", "bash", str(self._script())])
        self.assertEqual(code, kda.EXIT_EVIDENCE)
        record = json.loads(
            (self.log_dir / "build_guard.json").read_text(encoding="utf-8"))
        self.assertFalse(record["passed"])
        self.assertTrue(any("determinism probe" in problem
                            for problem in record["problems"]))

    def test_cli_replay_flags_are_exclusive_and_need_a_reason(self):
        base = [
            "run", "--stage", "build", "--log-dir", str(self.log_dir),
            "--cwd", str(self.workspace), "--build-guard",
            "--expect-json", "runs/run_001/build/manifest.json"]
        code = kda.main(base + [
            "--build-guard-idle-rebuild",
            "--build-guard-replay-not-required", "helper",
            "--", "bash", str(self._script())])
        self.assertEqual(code, kda.EXIT_USAGE)
        code = kda.main(base + [
            "--build-guard-replay-not-required", " ",
            "--", "bash", str(self._script())])
        self.assertEqual(code, kda.EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
