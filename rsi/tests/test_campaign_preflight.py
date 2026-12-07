"""Tests for the pre-freeze campaign preflight and its freeze binding."""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

from rsi import campaign  # noqa: E402
import kda  # noqa: E402
from rsi import kda_rsi as rsi_cli  # noqa: E402

BASE_ENV = {
    "KDA": "/opt/kda",
    "RUN_ID": "run_dev1",
    "DEVICE": "1",
    "WORKSPACE_MANIFEST": "/evals/workspace.json",
    "LEDGER": "/evals/ledger.jsonl",
    "CAMPAIGN": "/evals/campaign.yaml",
    "CAMPAIGN_LEDGER": "/evals/experience.jsonl",
}
PACKAGE_ENV = {
    "TASK_PACKAGE": "/evals/package",
    "DUEL_RUN": "run_dev_duel",
    "INCUMBENT_RUN": "run_dev_inc",
    "CANDIDATE_RUN": "run_dev_cand",
    "DUEL_BUILD_RUN": "run_dev_cand",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_package(root: Path, package_id: str, family: str,
                  workloads: list[str], role: str) -> dict:
    package = root / "packages" / package_id
    (package / "eval").mkdir(parents=True)
    task = package / "task.yaml"
    env = "$KDA $RUN_ID $DEVICE $TASK_PACKAGE $WORKSPACE_MANIFEST " \
          "$LEDGER $CAMPAIGN $CAMPAIGN_LEDGER"
    duel_env = "$DUEL_RUN $INCUMBENT_RUN $CANDIDATE_RUN $DUEL_BUILD_RUN"
    lines = ["kernel:", "  workloads:"]
    lines.extend(f"    - name: {name}" for name in workloads)
    lines.extend([
        "commands:",
        f"  build: \"true {env}\"",
        f"  validate: \"true {env}\"",
        f"  benchmark: \"true {env}\"",
        f"  duel: \"true {env} {duel_env}\"",
    ])
    task.write_text("\n".join(lines) + "\n", encoding="utf-8")
    evaluator = package / "eval" / "evaluator.py"
    evaluator.write_text("pass\n", encoding="utf-8")
    manifest = {
        "package_id": package_id,
        "task_yaml": "task.yaml",
        "task_yaml_sha256": sha(task),
        "evaluator_files": {"eval/evaluator.py": sha(evaluator)},
    }
    (package / "package.json").write_text(json.dumps(manifest),
                                          encoding="utf-8")
    return {
        "package_id": package_id,
        "path": str(package),
        "operator_family": family,
        "role": role,
        "manifest_sha256": sha(package / "package.json"),
        "task_yaml_sha256": sha(task),
        "evaluator_hashes": dict(manifest["evaluator_files"]),
        "held_out_sha256": None,
    }


def layout(root: Path, *, alpha_extras: bool = True) -> dict:
    alpha = write_package(root, "pkg-alpha", "alpha",
                          ["main", "g0", "g1", "edge_a"], "measured")
    beta = write_package(root, "pkg-beta", "beta",
                         ["main", "g0"], "measured")
    gamma = write_package(root, "pkg-gamma", "gamma",
                          ["main", "g0"], "test")
    alpha_entry = dict(alpha)
    if alpha_extras:
        alpha_entry["validation_extras"] = ["edge_a"]
    packages = [alpha_entry, beta, gamma]
    alpha_names = ["main", "g0", "g1"]
    beta_names = ["main", "g0"]
    gamma_names = ["main", "g0"]
    workloads = []
    for package, names in ((alpha, alpha_names), (beta, beta_names),
                           (gamma, gamma_names)):
        for name in names:
            workloads.append({
                "name": f"{package['operator_family']}_{name}",
                "package_id": package["package_id"],
                "workload": name,
                "operator_family": package["operator_family"],
                "library": "lib",
                "chip": "C500",
                "sdk": "3.8.2.6",
                "dtype": "bf16",
                "shape": "s",
                "role": ("test" if package["role"] == "test"
                         else "validation"),
            })
    manifest = {
        "campaign_id": "campaign-preflight-test",
        "kda_commit": "a" * 40,
        "wiki_commit": None,
        "evaluator_packages": packages,
        "workloads": workloads,
        "split_sha256": campaign.split_sha256(workloads),
        "duel_pairs": [
            {
                "package_id": "pkg-alpha",
                "operator_family": "alpha",
                "incumbent_run": "run_dev_inc",
                "incumbent_id": "candidate_000",
                "candidate_run": "run_dev_cand",
                "candidate_id": "candidate_001",
                "duel_run": "run_dev_duel",
                "duel_build_run": "run_dev_cand",
            },
            {
                "package_id": "pkg-beta",
                "operator_family": "beta",
                "incumbent_run": "run_dev_inc",
                "incumbent_id": "candidate_000",
                "candidate_run": "run_dev_cand",
                "candidate_id": "candidate_001",
                "duel_run": "run_dev_duel_beta",
                "duel_build_run": "run_dev_cand",
            },
        ],
        "budget": {
            "wall_min": 60,
            "gpu_minutes": 60,
            "tokens": "not_instrumented",
            "attempts": 20,
            "k_repeats": 1,
            "measured_arms": ["a", "b", "c", "d"],
            "paired_items": 20,
            "mde_pct": 3.0,
        },
        "policy": {
            "promotion": "package task.yaml",
            "aa_estimator": "arm-median-half-split",
            "tie_pct": 3.0,
            "lambda": 2.0,
            "broken_fraction_max": 0.34,
            "guard_weights": {"main": 1.0},
        },
        "selection": {
            "decision_ledger": str(root / "decisions.jsonl"),
            "required_for_test": True,
        },
    }
    path = root / "campaign.yaml"
    path.write_text(yaml.safe_dump(manifest, sort_keys=False),
                    encoding="utf-8")
    artifacts = {
        "alpha": dev_artifacts(root, "alpha", alpha_names + ["edge_a"],
                               alpha_names),
        "beta": dev_artifacts(root, "beta", beta_names, beta_names),
        "gamma": dev_artifacts(root, "gamma", gamma_names + ["edge_g"],
                               gamma_names),
    }
    for family in ("alpha", "beta"):
        duel = root / "dev" / f"{family}-duel.json"
        names = alpha_names if family == "alpha" else beta_names
        run_id = "run_dev_duel" if family == "alpha" else "run_dev_duel_beta"
        duel.write_text(json.dumps({
            "run_id": run_id,
            "incumbent_run": "run_dev_inc",
            "candidate_run": "run_dev_cand",
            "duel_build_run": "run_dev_cand",
            "candidate_id": "candidate_001",
            "incumbent_id": "candidate_000",
            "task_package": {
                "package_id": f"pkg-{family}",
                "task_yaml_sha256": next(
                    package["task_yaml_sha256"] for package in packages
                    if package["package_id"] == f"pkg-{family}"),
            },
            "valid": True,
            "workloads": [{"name": name} for name in names],
        }), encoding="utf-8")
        artifacts[family]["duel"] = str(duel)
    return {"path": path, "manifest": manifest, "artifacts": artifacts}


def dev_artifacts(root: Path, family: str, correctness: list[str],
                  benchmark: list[str]) -> dict:
    directory = root / "dev"
    directory.mkdir(parents=True, exist_ok=True)
    out = {}
    for kind, names in (("correctness", correctness),
                        ("benchmark", benchmark)):
        path = directory / f"{family}-{kind}.json"
        path.write_text(json.dumps(
            {"workloads": [{"name": name} for name in names]}),
            encoding="utf-8")
        out[kind] = str(path)
    return out


def spec(layout_: dict) -> dict:
    packages = []
    for family in ("alpha", "beta", "gamma"):
        package_id = f"pkg-{family}"
        artifacts = layout_["artifacts"][family]
        role = "test" if family == "gamma" else "validation"
        env = dict(PACKAGE_ENV)
        if family == "beta":
            env["DUEL_RUN"] = "run_dev_duel_beta"
        entry = {
            "package_id": package_id,
            "env": env,
            "correctness": {"path": artifacts["correctness"], "role": role},
            "benchmark": {"path": artifacts["benchmark"], "role": role},
        }
        if family != "gamma":
            entry["duel"] = {"path": artifacts["duel"]}
        else:
            entry["deferred_env"] = ["SELECTION"]
        packages.append(entry)
    return {"campaign_id": layout_["manifest"]["campaign_id"],
            "env": dict(BASE_ENV), "packages": packages}


def make_freeze(contract: dict, preflight_path: Path) -> dict:
    return {
        "campaign_id": contract["campaign_id"],
        "manifest_sha256": contract["manifest_sha256"],
        "kda_commit": contract["kda_commit"],
        "wiki_commit": contract["wiki_commit"],
        "frozen_at": "2026-12-06T00:00:00Z",
        "packages": {
            package_id: {
                "manifest_sha256": package["manifest_sha256"],
                "task_yaml_sha256": package["task_yaml_sha256"],
                "evaluator_hashes": package["evaluator_hashes"],
            }
            for package_id, package in contract["packages"].items()
        },
        "preflight": {
            "path": str(preflight_path),
            "sha256": sha(preflight_path),
            "campaign_id": contract["campaign_id"],
            "manifest_sha256": contract["manifest_sha256"],
            "passed": True,
        },
    }


class PreflightTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def run_preflight(self, spec_payload: dict, contract: dict) -> dict:
        spec_path = self.root / "preflight-spec.json"
        spec_path.write_text(json.dumps(spec_payload), encoding="utf-8")
        return campaign.preflight(contract, spec_payload, spec_path)

    def test_valid_preflight_passes_and_binds(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        record = self.run_preflight(spec(data), contract)
        self.assertTrue(record["passed"], record["problems"])
        self.assertEqual(set(record["packages"]),
                         {"pkg-alpha", "pkg-beta", "pkg-gamma"})
        self.assertTrue(record["packages"]["pkg-gamma"]["deferred_env"],
                        ["SELECTION"])
        out = self.root / "campaign-preflight.json"
        out.write_text(json.dumps(record), encoding="utf-8")
        freeze = make_freeze(contract, out)
        self.assertEqual(campaign.check_freeze(contract, freeze), [])

        spec_path = self.root / "preflight-spec.json"
        output = self.root / "preflight-cli.json"
        code = rsi_cli.main([
            "campaign-preflight", "--campaign", str(data["path"]),
            "--preflight", str(spec_path), "--output", str(output)])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(output.read_text())["passed"])

    def test_missing_declared_extra_is_rejected(self):
        data = layout(self.root, alpha_extras=False)
        contract = campaign.load(data["path"])
        record = self.run_preflight(spec(data), contract)
        self.assertFalse(record["passed"])
        problems = " ".join(record["problems"])
        self.assertIn("edge_a", problems)

    def test_missing_campaign_workload_is_rejected(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        payload = spec(data)
        correctness = data["artifacts"]["alpha"]["correctness"]
        Path(correctness).write_text(json.dumps(
            {"workloads": [{"name": "main"}, {"name": "g0"},
                           {"name": "edge_a"}]}), encoding="utf-8")
        record = self.run_preflight(payload, contract)
        self.assertFalse(record["passed"])
        self.assertTrue(any("misses campaign workloads" in problem
                            for problem in record["problems"]), record["problems"])

    def test_test_benchmark_extra_is_rejected(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        benchmark = data["artifacts"]["gamma"]["benchmark"]
        Path(benchmark).write_text(json.dumps(
            {"workloads": [{"name": "main"}, {"name": "g0"},
                           {"name": "edge_g"}]}), encoding="utf-8")
        record = self.run_preflight(spec(data), contract)
        self.assertFalse(record["passed"])
        self.assertTrue(any("non-test workloads" in problem
                            for problem in record["problems"]), record["problems"])

    def test_empty_duel_run_is_rejected(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        payload = spec(data)
        payload["packages"][0]["env"]["DUEL_RUN"] = ""
        out = self.root / "preflight-spec.json"
        out.write_text(json.dumps(payload), encoding="utf-8")
        code = rsi_cli.main([
            "campaign-preflight", "--campaign", str(data["path"]),
            "--preflight", str(out)])
        self.assertEqual(code, 5)

    def test_duel_identity_mismatch_is_rejected(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        duel = Path(data["artifacts"]["alpha"]["duel"])
        document = json.loads(duel.read_text())
        document["run_id"] = "run_dev_duel_other"
        duel.write_text(json.dumps(document), encoding="utf-8")
        record = self.run_preflight(spec(data), contract)
        self.assertFalse(record["passed"])
        self.assertTrue(any("DUEL_RUN" in problem
                            for problem in record["problems"]), record["problems"])

    def test_undeclared_command_variable_is_rejected(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        payload = spec(data)
        del payload["env"]["LEDGER"]
        record = self.run_preflight(payload, contract)
        self.assertFalse(record["passed"])
        self.assertTrue(any("$LEDGER" in problem
                            for problem in record["problems"]), record["problems"])

    def test_every_package_must_be_present(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        payload = spec(data)
        payload["packages"] = payload["packages"][:-1]
        record = self.run_preflight(payload, contract)
        self.assertFalse(record["passed"])
        self.assertTrue(any("misses packages" in problem
                            for problem in record["problems"]), record["problems"])

    def test_measured_package_cannot_defer_env(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        payload = spec(data)
        payload["packages"][0]["deferred_env"] = ["SELECTION"]
        out = self.root / "preflight-spec.json"
        out.write_text(json.dumps(payload), encoding="utf-8")
        code = rsi_cli.main([
            "campaign-preflight", "--campaign", str(data["path"]),
            "--preflight", str(out)])
        self.assertEqual(code, 5)

    def test_require_selection_false_only_skips_the_selection_check(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        names = ["main", "g0"]
        problems = campaign.check_stage(
            contract, "test", names, None, package_id="pkg-gamma")
        self.assertTrue(any("selection" in problem for problem in problems))
        self.assertEqual(campaign.check_stage(
            contract, "test", names, None, package_id="pkg-gamma",
            require_selection=False), [])

    def test_freeze_requires_a_preflight(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        gate = self.root / "gate.json"
        gate.write_text(json.dumps(self.run_preflight(spec(data), contract)),
                        encoding="utf-8")
        freeze = make_freeze(contract, gate)
        del freeze["preflight"]
        self.assertTrue(any("preflight is required" in problem
                            for problem in campaign.check_freeze(
                                contract, freeze)))

    def test_freeze_rejects_a_failed_or_stale_preflight(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        gate = self.root / "gate.json"
        failing = self.run_preflight(spec(data), contract)
        failing["passed"] = False
        gate.write_text(json.dumps(failing), encoding="utf-8")
        freeze = make_freeze(contract, gate)
        self.assertTrue(any("not a passing preflight" in problem
                            for problem in campaign.check_freeze(
                                contract, freeze)))
        gate.write_text(json.dumps(self.run_preflight(spec(data), contract)),
                        encoding="utf-8")
        freeze = make_freeze(contract, gate)
        self.assertEqual(campaign.check_freeze(contract, freeze), [])
        freeze["preflight"]["sha256"] = "0" * 64
        self.assertTrue(any("sha256" in problem
                            for problem in campaign.check_freeze(
                                contract, freeze)))

    def test_freeze_rejects_a_preflight_for_another_manifest(self):
        data = layout(self.root)
        contract = campaign.load(data["path"])
        gate = self.root / "gate.json"
        record = self.run_preflight(spec(data), contract)
        record["manifest_sha256"] = "0" * 64
        gate.write_text(json.dumps(record), encoding="utf-8")
        freeze = make_freeze(contract, gate)
        self.assertTrue(any("manifest_sha256" in problem
                            for problem in campaign.check_freeze(
                                contract, freeze)))


if __name__ == "__main__":
    unittest.main()
