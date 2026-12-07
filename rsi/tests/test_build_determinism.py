"""Tests for the toolchain determinism probe and its guard binding.

No GPU and no MetaX compiler are required: the build script is a shell fixture
that writes a manifest and a binary, and `bash` is the declared compiler.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import build_determinism  # noqa: E402
import build_guard  # noqa: E402
from rsi import campaign  # noqa: E402
import kda  # noqa: E402
from rsi import kda_rsi as rsi_cli  # noqa: E402


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ProbeFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.workspace = self.tmp / "ws"
        self.workspace.mkdir()
        (self.workspace / "src").mkdir()
        (self.workspace / "src" / "a.cu").write_bytes(b"kernel\n")
        self.counter = self.tmp / "counter"
        self.script = self.workspace / "build.sh"
        self.build = self.workspace / "build"
        self.manifest = self.build / "manifest.json"
        self.artifacts = ["build/source.sha256", "build/binary.sha256",
                          "build/runner"]

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_script(self, *, nondeterministic: bool = False,
                     skip_binary: bool = False,
                     conflict_at: int | None = None) -> None:
        body = []
        body.append("set -e")
        body.append("mkdir -p build")
        if nondeterministic:
            body.append('N=$(cat "$COUNTER" 2>/dev/null || echo 0)')
            body.append('N=$((N+1)); printf "%s\\n" "$N" > "$COUNTER"')
            body.append('printf "%*s" "$N" "" | tr " " "x" > build/runner')
        elif conflict_at is not None:
            body.append('N=$(cat "$COUNTER" 2>/dev/null || echo 0)')
            body.append('N=$((N+1)); printf "%s\\n" "$N" > "$COUNTER"')
            body.append('if [ "$N" -eq %d ]; then' % conflict_at)
            body.append('  printf "conflicting binary %s\\n" "$N" > build/runner')
            body.append('else')
            body.append('  printf "fixed binary\\n" > build/runner')
            body.append('fi')
        else:
            body.append('printf "fixed binary\\n" > build/runner')
        body.append('SRC=$(printf "source\\n" | sha256sum | awk \'{print $1}\')')
        body.append('BIN=$(sha256sum build/runner | awk \'{print $1}\')')
        body.append('printf "%s\\n" "$SRC" > build/source.sha256')
        body.append('printf "%s\\n" "$BIN" > build/binary.sha256')
        body.append(
            'python3 - "$SRC" "$BIN" build/manifest.json <<\'PY\'\n'
            'import hashlib, json, sys\n'
            'src, binary, out = sys.argv[1:4]\n'
            'source_file = hashlib.sha256(open("src/a.cu", "rb").read()).hexdigest()\n'
            'json.dump({"source_sha256": src, "binary_sha256": binary,\n'
            '           "source_files": {"src/a.cu": source_file}}, open(out, "w"))\n'
            'PY')
        if skip_binary:
            body.append("rm -f build/runner")
        self.script.write_text("\n".join(body) + "\n", encoding="utf-8")

    def env(self, **extra: str) -> dict[str, str]:
        env = dict(os.environ)
        env["COUNTER"] = str(self.counter)
        env.update(extra)
        return env

    def probe(self, **kwargs) -> dict:
        options = {
            "workspace": self.workspace,
            "manifest": self.manifest,
            "build_dir": self.build,
            "artifacts": self.artifacts,
            "env": self.env(),
            "compiler": "bash",
        }
        options.update(kwargs)
        return build_determinism.probe(["bash", "build.sh"], **options)


class ClassificationTest(ProbeFixture):
    def test_deterministic_pairs(self):
        self.write_script()
        record = self.probe()
        self.assertEqual(record["state"], "deterministic", record["problems"])
        self.assertTrue(record["passed"])
        self.assertTrue(record["comparison"]["binary_equal"])
        self.assertTrue(record["comparison"]["size_equal"])
        self.assertTrue(record["compiler"]["found"])
        self.assertEqual(record["compiler"]["name"], "bash")
        self.assertIsNotNone(record["compiler"]["sha256"])
        self.assertEqual(len(record["builds"]),
                         build_determinism.DEFAULT_PAIRS * 2)
        self.assertEqual(len(record["pair_results"]),
                         build_determinism.DEFAULT_PAIRS)
        sampling = record["sampling"]
        self.assertEqual(sampling["pairs_requested"],
                         build_determinism.DEFAULT_PAIRS)
        self.assertEqual(sampling["pairs_completed"],
                         build_determinism.DEFAULT_PAIRS)
        self.assertEqual(sampling["confidence"], "sampled")
        self.assertEqual(sampling["escalation"],
                         build_determinism.ESCALATION)
        for pair in record["pair_results"]:
            self.assertTrue(pair["equal"], pair)
        for build in record["builds"]:
            self.assertEqual(build["exit_code"], 0)
            self.assertGreater(build["binary_size"], 0)
            self.assertGreaterEqual(build["duration_s"], 0)

    def test_conflicting_pair_escalates(self):
        self.write_script(conflict_at=5)
        retry = build_determinism.retry_policy(4)
        record = self.probe(retry=retry)
        self.assertEqual(record["state"], "nondeterministic",
                         record["problems"])
        self.assertTrue(record["passed"], record["problems"])
        self.assertEqual(record["sampling"]["pairs_completed"], 3)
        self.assertEqual(record["sampling"]["confidence"], "conflict")
        self.assertEqual(len(record["builds"]), 6)
        self.assertTrue(record["pair_results"][0]["equal"])
        self.assertTrue(record["pair_results"][1]["equal"])
        self.assertFalse(record["pair_results"][2]["equal"])

    def test_conflict_without_retry_policy_fails(self):
        self.write_script(conflict_at=5)
        record = self.probe()
        self.assertEqual(record["state"], "nondeterministic")
        self.assertFalse(record["passed"])
        self.assertTrue(any("retry policy" in problem
                            for problem in record["problems"]))

    def test_under_sampled_is_not_tested(self):
        self.write_script()
        record = self.probe(pairs=2, min_pairs=4)
        self.assertEqual(record["state"], "not_tested", record["problems"])
        self.assertFalse(record["passed"])
        self.assertEqual(record["sampling"]["pairs_completed"], 2)
        self.assertEqual(record["sampling"]["confidence"], "insufficient")
        self.assertEqual(len(record["builds"]), 4)
        self.assertTrue(any("under-sampled" in problem
                            for problem in record["problems"]))

    def test_nondeterministic_pairs_with_retry_policy(self):
        self.write_script(nondeterministic=True)
        retry = build_determinism.retry_policy(4)
        record = self.probe(retry=retry)
        self.assertEqual(record["state"], "nondeterministic",
                         record["problems"])
        self.assertTrue(record["passed"], record["problems"])
        self.assertEqual(record["retry_policy"], retry)
        self.assertFalse(record["comparison"]["binary_equal"])
        self.assertEqual(record["sampling"]["pairs_completed"], 1)
        first, second = record["builds"]
        self.assertNotEqual(first["binary_sha256"], second["binary_sha256"])
        self.assertNotEqual(first["binary_size"], second["binary_size"])

    def test_nondeterministic_pair_without_retry_policy_fails(self):
        self.write_script(nondeterministic=True)
        record = self.probe()
        self.assertEqual(record["state"], "nondeterministic")
        self.assertFalse(record["passed"])
        self.assertTrue(any("retry policy" in problem
                            for problem in record["problems"]))

    def test_missing_compiler_is_not_tested(self):
        self.write_script()
        record = self.probe(compiler="definitely-not-a-compiler")
        self.assertEqual(record["state"], "not_tested")
        self.assertFalse(record["passed"])
        self.assertEqual(record["builds"], [])
        self.assertTrue(any("not found" in problem
                            for problem in record["problems"]))

    def test_missing_artifact_is_not_tested(self):
        self.write_script(skip_binary=True)
        record = self.probe()
        self.assertEqual(record["state"], "not_tested", record["problems"])
        self.assertFalse(record["passed"])
        self.assertTrue(any("artifact" in problem
                            for problem in record["problems"]))

    def test_missing_manifest_is_not_tested(self):
        self.write_script()
        record = self.probe(manifest=self.tmp / "missing.json")
        self.assertEqual(record["state"], "not_tested")
        self.assertTrue(any("manifest missing" in problem
                            for problem in record["problems"]))

    def test_failed_build_is_not_tested(self):
        self.script.write_text("set -e\nexit 9\n", encoding="utf-8")
        record = self.probe()
        self.assertEqual(record["state"], "not_tested")
        self.assertTrue(any("exited 9" in problem
                            for problem in record["problems"]))

    def test_idle_mode_replays_cheaply(self):
        self.write_script()
        record = self.probe(mode="idle")
        self.assertEqual(record["state"], "deterministic", record["problems"])
        self.assertTrue(record["passed"])

    def test_probe_restores_the_formal_build(self):
        self.write_script()
        self.build.mkdir()
        sentinel = self.build / "formal.bin"
        sentinel.write_bytes(b"formal artifact\n")
        record = self.probe()
        self.assertTrue(record["snapshot_restored"])
        self.assertEqual(sentinel.read_bytes(), b"formal artifact\n")
        self.assertFalse((self.build / "runner").exists())

    def test_retry_policy_validation(self):
        with self.assertRaises(build_determinism.DeterminismError):
            build_determinism.retry_policy(0)
        with self.assertRaises(build_determinism.DeterminismError):
            build_determinism.retry_policy(2, identity_check="post_only")
        self.assertEqual(build_determinism.retry_policy(2),
                         {"max_attempts": 2,
                          "identity_check": "pre_post"})

    def test_load_accepts_a_v1_record(self):
        path = self.tmp / "v1.json"
        path.write_text(json.dumps({
            "schema": "kda-build-determinism/1",
            "state": "deterministic",
            "retry_policy": None,
            "compiler": {"name": "bash", "found": True},
        }), encoding="utf-8")
        self.assertEqual(build_determinism.load(path)["state"],
                         "deterministic")

    def test_bad_mode_is_rejected(self):
        self.write_script()
        with self.assertRaises(build_determinism.DeterminismError):
            self.probe(mode="sometimes")


class CliTest(ProbeFixture):
    def test_cli_writes_a_deterministic_record(self):
        self.write_script()
        output = self.tmp / "determinism.json"
        code = rsi_cli.main([
            "build-determinism", "--workspace", str(self.workspace),
            "--manifest", "build/manifest.json", "--build-dir", "build",
            "--artifact", "build/source.sha256",
            "--artifact", "build/binary.sha256",
            "--artifact", "build/runner",
            "--compiler", "bash", "--output", str(output),
            "--", "bash", "build.sh"])
        self.assertEqual(code, 0)
        record = build_determinism.load(output)
        self.assertEqual(record["state"], "deterministic")

    def test_cli_returns_tool_exit_for_not_tested(self):
        self.write_script()
        output = self.tmp / "determinism.json"
        code = rsi_cli.main([
            "build-determinism", "--workspace", str(self.workspace),
            "--manifest", "build/manifest.json", "--build-dir", "build",
            "--artifact", "build/runner",
            "--compiler", "definitely-not-a-compiler",
            "--output", str(output), "--", "bash", "build.sh"])
        self.assertEqual(code, kda.EXIT_TOOL)
        self.assertEqual(build_determinism.load(output)["state"], "not_tested")


class CampaignBindingTest(ProbeFixture):
    def _guard(self, determinism: dict | None,
               replay_mode: str = "not_required") -> tuple[dict, dict, Path]:
        manifest = {"source_sha256": "1" * 64, "binary_sha256": "2" * 64}
        manifest_path = self.tmp / "manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        guard = {
            "schema": "kda-build-guard/1",
            "passed": True,
            "replay": {"mode": replay_mode, "reason": "helper"},
            "determinism": determinism,
            "phases": {
                "pre": {"phase": "pre", "clear": True, "passed": True},
                "post": {
                    "phase": "post", "passed": True,
                    "manifest": str(manifest_path),
                    "manifest_sha256": sha(manifest_path.read_bytes()),
                    "source_sha256": manifest["source_sha256"],
                    "binary_sha256": manifest["binary_sha256"],
                },
            },
        }
        path = self.tmp / "guard.json"
        path.write_text(json.dumps(guard), encoding="utf-8")
        return guard, manifest, manifest_path

    def _check(self, guard: dict, manifest: dict, manifest_path: Path):
        return campaign._check_build_guard(
            {"path": str(self.tmp / "guard.json")}, manifest_path, manifest,
            sha(manifest_path.read_bytes()),
            {"required": True, "idle_rebuild": "optional"})

    def _probe_binding(self, state: str, retry: dict | None,
                       schema: str = "kda-build-determinism/1",
                       sampling: dict | None = None) -> dict:
        record = {"schema": schema, "state": state,
                  "compiler": {"name": "bash", "found": True},
                  "retry_policy": retry}
        if sampling is not None:
            record["sampling"] = sampling
            record["pair_results"] = [
                {"pair": index + 1, "equal": True}
                for index in range(sampling.get("pairs_completed", 0))]
        path = self.tmp / "probe.json"
        path.write_text(json.dumps(record), encoding="utf-8")
        binding = {"path": str(path), "sha256": sha(path.read_bytes()),
                   "state": state, "retry_policy": retry,
                   "compiler": record["compiler"]}
        if sampling is not None:
            binding["sampling"] = sampling
        return binding

    @staticmethod
    def _sampling(completed: int = 4, minimum: int = 4,
                  confidence: str = "sampled",
                  escalation: str = "conflict_marks_nondeterministic") -> dict:
        return {"pairs_requested": max(completed, minimum),
                "pairs_completed": completed, "min_pairs": minimum,
                "confidence": confidence, "escalation": escalation}

    def test_lineage_rejects_a_skip_without_a_probe(self):
        guard, manifest, manifest_path = self._guard(None)
        _, problems = self._check(guard, manifest, manifest_path)
        self.assertTrue(any("determinism probe" in problem
                            for problem in problems))

    def test_lineage_rejects_a_deterministic_probe_for_a_skip(self):
        binding = self._probe_binding("deterministic", None)
        guard, manifest, manifest_path = self._guard(binding)
        _, problems = self._check(guard, manifest, manifest_path)
        self.assertTrue(any("nondeterministic" in problem
                            for problem in problems))

    def test_lineage_accepts_a_nondeterministic_probe_with_retry(self):
        retry = {"max_attempts": 3, "identity_check": "pre_post"}
        binding = self._probe_binding("nondeterministic", retry)
        guard, manifest, manifest_path = self._guard(binding)
        record, problems = self._check(guard, manifest, manifest_path)
        self.assertEqual(problems, [])
        self.assertTrue(record["passed"])
        self.assertEqual(record["determinism"]["state"], "nondeterministic")

    def test_lineage_rejects_a_probe_hash_mismatch(self):
        retry = {"max_attempts": 3, "identity_check": "pre_post"}
        binding = self._probe_binding("nondeterministic", retry)
        binding["sha256"] = "0" * 64
        guard, manifest, manifest_path = self._guard(binding)
        _, problems = self._check(guard, manifest, manifest_path)
        self.assertTrue(any("sha256" in problem for problem in problems))

    def test_v2_sampled_deterministic_probe_is_accepted(self):
        binding = self._probe_binding(
            "deterministic", None, "kda-build-determinism/2",
            self._sampling())
        guard, manifest, manifest_path = self._guard(
            binding, replay_mode="required")
        _, problems = self._check(guard, manifest, manifest_path)
        self.assertEqual(problems, [])
        self.assertTrue(binding["sampling"]["pairs_completed"] >= 4)

    def test_v2_under_sampled_deterministic_probe_is_rejected(self):
        sampling = self._sampling(completed=2, minimum=4)
        binding = self._probe_binding(
            "deterministic", None, "kda-build-determinism/2", sampling)
        guard, manifest, manifest_path = self._guard(
            binding, replay_mode="required")
        _, problems = self._check(guard, manifest, manifest_path)
        self.assertTrue(any("minimum of 4 equal pairs" in problem
                            for problem in problems))

    def test_v2_wrong_escalation_is_rejected(self):
        sampling = self._sampling(escalation="ignore_conflicts")
        binding = self._probe_binding(
            "deterministic", None, "kda-build-determinism/2", sampling)
        guard, manifest, manifest_path = self._guard(
            binding, replay_mode="required")
        _, problems = self._check(guard, manifest, manifest_path)
        self.assertTrue(any("escalation" in problem for problem in problems))

    def test_v2_sampling_binding_mismatch_is_rejected(self):
        binding = self._probe_binding(
            "deterministic", None, "kda-build-determinism/2",
            self._sampling())
        binding["sampling"] = self._sampling(completed=3, minimum=4)
        guard, manifest, manifest_path = self._guard(
            binding, replay_mode="required")
        _, problems = self._check(guard, manifest, manifest_path)
        self.assertTrue(any("sampling does not match" in problem
                            for problem in problems))

    def test_v2_deterministic_without_pair_results_is_rejected(self):
        binding = self._probe_binding(
            "deterministic", None, "kda-build-determinism/2",
            self._sampling())
        path = Path(binding["path"])
        record = json.loads(path.read_text(encoding="utf-8"))
        record.pop("pair_results")
        path.write_text(json.dumps(record), encoding="utf-8")
        binding["sha256"] = sha(path.read_bytes())
        guard, manifest, manifest_path = self._guard(
            binding, replay_mode="required")
        _, problems = self._check(guard, manifest, manifest_path)
        self.assertTrue(any("per-pair results" in problem
                            for problem in problems))


if __name__ == "__main__":
    unittest.main()
