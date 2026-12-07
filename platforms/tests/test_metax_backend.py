"""Unit tests for the MetaX backend and the shared command runner.

These tests use mocks and temporary directories; no GPU is required. They cover
the contract from platforms/docs/metax-platform.md: environment merge, SDK error
reporting, device parsing, probe serialization, trace validation, profile
failure handling and the rule that a missing profiler is never reported as a
successful collection.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import kda  # noqa: E402
import stage_runner  # noqa: E402
from command_runner import run_command  # noqa: E402
from platforms import MetaXBackend, get_backend  # noqa: E402
from platforms.base import ClockSnapshot, ProfileSpec  # noqa: E402
from platforms.metax import ToolRun  # noqa: E402

MX_SMI_LIST = """
GPU#0    MXC500      0000:08:00.0   Available (UUID: GPU-aaaa)
GPU#1    MXC500      0000:09:00.0   Available (UUID: GPU-bbbb)
"""
MX_SMI_VERSIONS = """
GPU#0  MXC500  0000:08:00.0
    Version
        MACA                                      : 3.8.2.6
        BIOS                                      : 1.25.1.0
        KMD                                       : 2.15.9
"""
MX_SMI_CLOCK = """
GPU#0  MXC500  0000:08:00.0
    Clock
        XCORE                                     : 428 MHz
        MC                                        : 1800 MHz
        VPUE                                      : 535 MHz
        VPUD                                      : 525 MHz

GPU#4  MXC500  0000:32:00.0
    Clock
        XCORE                                     : 1125 MHz
        MC                                        : 1800 MHz
        VPUE                                      : 535 MHz
        VPUD                                      : 525 MHz
"""


def make_maca_tree(root: Path, cucc: bool = True) -> tuple[Path, Path]:
    maca = root / "maca"
    (maca / "bin").mkdir(parents=True)
    (maca / "lib").mkdir()
    bridge = maca / "tools" / "cu-bridge"
    (bridge / "bin").mkdir(parents=True)
    if cucc:
        (bridge / "bin" / "cucc").write_text("#!/bin/sh\n", encoding="utf-8")
    return maca, bridge


class BackendFactoryTest(unittest.TestCase):
    def test_metax_backend_is_selected(self):
        self.assertIsInstance(get_backend("metax"), MetaXBackend)

    def test_unknown_platform_fails(self):
        with self.assertRaises(ValueError):
            get_backend("nvidia")


class PrepareEnvTest(unittest.TestCase):
    def test_merges_without_overwriting_existing_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            maca, bridge = make_maca_tree(Path(tmp))
            base = {
                "MACA_PATH": str(maca),
                "PATH": "/original/bin",
                "LD_LIBRARY_PATH": "/original/lib",
                "HOME": "/home/test",
            }
            env = MetaXBackend().prepare_env(base)

            self.assertEqual(base["PATH"], "/original/bin")  # input untouched
            self.assertEqual(base["LD_LIBRARY_PATH"], "/original/lib")
            entries = env["PATH"].split(":")
            self.assertIn("/original/bin", entries)
            self.assertIn(str(maca / "bin"), entries)
            self.assertIn(str(bridge / "bin"), entries)
            self.assertIn("/original/lib", env["LD_LIBRARY_PATH"].split(":"))
            self.assertIn(str(maca / "lib"), env["LD_LIBRARY_PATH"].split(":"))
            self.assertEqual(env["MACA_PATH"], str(maca))
            self.assertEqual(env["CUCC_PATH"], str(bridge))
            self.assertEqual(env["HOME"], "/home/test")

    def test_existing_llvm_and_ompi_dirs_are_merged(self):
        with tempfile.TemporaryDirectory() as tmp:
            maca, bridge = make_maca_tree(Path(tmp))
            (maca / "mxgpu_llvm" / "bin").mkdir(parents=True)
            (maca / "mxgpu_llvm" / "lib").mkdir()
            (maca / "ompi" / "lib").mkdir(parents=True)
            env = MetaXBackend().prepare_env({"MACA_PATH": str(maca), "PATH": ""})

            self.assertIn(str(maca / "mxgpu_llvm" / "bin"), env["PATH"].split(":"))
            self.assertIn(str(maca / "mxgpu_llvm" / "lib"),
                          env["LD_LIBRARY_PATH"].split(":"))
            self.assertIn(str(maca / "ompi" / "lib"),
                          env["LD_LIBRARY_PATH"].split(":"))

    def test_explicit_cucc_path_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            maca, _ = make_maca_tree(Path(tmp))
            other = Path(tmp) / "other-bridge"
            (other / "bin").mkdir(parents=True)
            (other / "bin" / "cucc").write_text("#!/bin/sh\n", encoding="utf-8")
            env = MetaXBackend().prepare_env({
                "MACA_PATH": str(maca), "CUCC_PATH": str(other), "PATH": ""})
            self.assertEqual(env["CUCC_PATH"], str(other))
            self.assertIn(str(other / "bin"), env["PATH"].split(":"))

    def test_missing_maca_path_is_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "does-not-exist"
            with self.assertRaisesRegex(RuntimeError, "MACA_PATH does not exist"):
                MetaXBackend().prepare_env({"MACA_PATH": str(missing)})

    def test_missing_cucc_is_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            maca, _ = make_maca_tree(Path(tmp), cucc=False)
            with self.assertRaisesRegex(RuntimeError, "cucc not found"):
                MetaXBackend().prepare_env({"MACA_PATH": str(maca)})


class DeviceParseTest(unittest.TestCase):
    def test_parses_unique_devices(self):
        chip, devices = MetaXBackend._parse_devices(MX_SMI_LIST)
        self.assertEqual(chip, "MXC500")
        self.assertEqual(len(devices), 2)
        self.assertEqual(devices[0]["index"], "0")
        self.assertEqual(devices[0]["pci_bus_id"], "0000:08:00.0")
        self.assertEqual(devices[0]["uuid"], "GPU-aaaa")

    def test_duplicate_lines_do_not_double_count(self):
        text = ("GPU#0 MXC500 0000:08:00.0 Available (UUID: GPU-a)\n"
                "GPU#0 MXC500 0000:08:00.0 Available (UUID: GPU-a)\n")
        chip, devices = MetaXBackend._parse_devices(text)
        self.assertEqual(chip, "MXC500")
        self.assertEqual(len(devices), 1)

    def test_selects_single_visible_device_by_index(self):
        _, devices = MetaXBackend._parse_devices(MX_SMI_LIST)
        selected = MetaXBackend._select_device(
            devices, {"CUDA_VISIBLE_DEVICES": "1"})
        self.assertEqual(selected["index"], "1")
        self.assertEqual(selected["pci_bus_id"], "0000:09:00.0")
        self.assertEqual(selected["visibility"], "CUDA_VISIBLE_DEVICES=1")
        self.assertEqual(selected["visibility_vars"],
                         {"CUDA_VISIBLE_DEVICES": "1"})

    def test_selects_single_visible_device_by_uuid(self):
        _, devices = MetaXBackend._parse_devices(MX_SMI_LIST)
        selected = MetaXBackend._select_device(
            devices, {"MACA_VISIBLE_DEVICES": "GPU-bbbb"})
        self.assertEqual(selected["index"], "1")

    def test_multi_visible_filter_is_unresolved(self):
        _, devices = MetaXBackend._parse_devices(MX_SMI_LIST)
        self.assertIsNone(MetaXBackend._select_device(
            devices, {"CUDA_VISIBLE_DEVICES": "0,1"}))

    def test_both_variables_naming_the_same_device_record_cuda(self):
        _, devices = MetaXBackend._parse_devices(MX_SMI_LIST)
        selected = MetaXBackend._select_device(
            devices, {"CUDA_VISIBLE_DEVICES": "1",
                      "MACA_VISIBLE_DEVICES": "GPU-bbbb"})
        self.assertEqual(selected["index"], "1")
        self.assertEqual(selected["visibility"], "CUDA_VISIBLE_DEVICES=1")
        self.assertEqual(selected["visibility_vars"],
                         {"CUDA_VISIBLE_DEVICES": "1",
                          "MACA_VISIBLE_DEVICES": "GPU-bbbb"})

    def test_conflicting_visibility_variables_are_unresolved(self):
        _, devices = MetaXBackend._parse_devices(MX_SMI_LIST)
        self.assertIsNone(MetaXBackend._select_device(
            devices, {"CUDA_VISIBLE_DEVICES": "0",
                      "MACA_VISIBLE_DEVICES": "1"}))

    def test_no_filter_selects_device_zero(self):
        _, devices = MetaXBackend._parse_devices(MX_SMI_LIST)
        selected = MetaXBackend._select_device(devices, {})
        self.assertEqual(selected["index"], "0")
        self.assertEqual(selected["visibility"], "unset")
        self.assertEqual(selected["visibility_vars"], {})

    def test_unavailable_device_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "not available"):
            MetaXBackend._parse_devices(
                "GPU#0 MXC500 0000:08:00.0 Not available\n")

    def test_missing_uuid_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "no UUID"):
            MetaXBackend._parse_devices(
                "GPU#0 MXC500 0000:08:00.0 Available\n")

    def test_unrecognized_output_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unrecognized"):
            MetaXBackend._parse_devices("mx-smi: command failed\n")

    def test_chip_name_is_normalized(self):
        self.assertEqual(MetaXBackend._normalize_chip("MXC500"), "C500")
        self.assertEqual(MetaXBackend._normalize_chip("MXC550"), "C550")
        self.assertEqual(MetaXBackend._normalize_chip("mixed"), "mixed")
        self.assertIsNone(MetaXBackend._normalize_chip(None))


class ClockParseTest(unittest.TestCase):
    def test_parses_clock_blocks(self):
        devices = MetaXBackend._parse_clock(MX_SMI_CLOCK)
        self.assertEqual(len(devices), 2)
        self.assertEqual(devices[0]["index"], "0")
        self.assertEqual(devices[0]["xcore_mhz"], 428)
        self.assertEqual(devices[0]["xcore_state"], "idle")
        self.assertEqual(devices[1]["pci_bus_id"], "0000:32:00.0")
        self.assertEqual(devices[1]["xcore_mhz"], 1125)
        self.assertEqual(devices[1]["xcore_state"], "boost")
        self.assertEqual(devices[1]["mc_mhz"], 1800)
        self.assertEqual(MetaXBackend._parse_clock(
            MX_SMI_CLOCK.replace(": 1125 MHz", ": 600 MHz"))[1]["xcore_state"],
            "intermediate")

    def test_selects_clock_by_visibility(self):
        devices = MetaXBackend._parse_clock(MX_SMI_CLOCK)
        selected = MetaXBackend._select_clock_device(
            devices, {"CUDA_VISIBLE_DEVICES": "4"})
        self.assertEqual(selected["pci_bus_id"], "0000:32:00.0")
        self.assertEqual(selected["xcore_mhz"], 1125)
        self.assertEqual(selected["xcore_state"], "boost")
        self.assertEqual(selected["visibility"], "CUDA_VISIBLE_DEVICES=4")

    def test_missing_xcore_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "no XCORE clock"):
            MetaXBackend._parse_clock(
                "GPU#0  MXC500  0000:08:00.0\n    Clock\n"
                "        MC                                        : 1800 MHz\n")


class ProbeTest(unittest.TestCase):
    def _fake_run(self, command, env, timeout=30.0):
        program = str(command[0])
        if program.endswith("mx-smi"):
            if command[1] == "-L":
                return ToolRun(MX_SMI_LIST, "", 0)
            if command[1] == "--show-version":
                return ToolRun(MX_SMI_VERSIONS, "", 0)
            if command[1] == "--version":
                return ToolRun("mx-smi 2.3.4", "", 0)
        if program.endswith(("cucc", "mxcc")):
            return ToolRun("mxcc version 1.0.0 (890c70f3aa)", "", 0)
        if program.endswith("gcc"):
            return ToolRun("gcc (Ubuntu 11.4.0-1ubuntu1~22.04) 11.4.0", "", 0)
        if "-c" in command:
            return ToolRun("2.10.0+metax3.8.2.2\n", "", 0)
        return ToolRun("", "", 0)

    def test_parses_chip_versions_and_serializes(self):
        env = {"MACA_PATH": "/fake/maca", "CUCC_PATH": "/fake/maca/tools/cu-bridge",
               "PATH": "/fake/bin", "LD_LIBRARY_PATH": "",
               "MACA_VISIBLE_DEVICES": "0"}
        with patch.dict(os.environ, {"MACA_VISIBLE_DEVICES": "0"}), \
                patch.object(MetaXBackend, "prepare_env", return_value=env), \
                patch.object(MetaXBackend, "_run", side_effect=self._fake_run), \
                patch.object(MetaXBackend, "_find_tracer", return_value=None), \
                patch.object(MetaXBackend, "_find_mcprofiler", return_value=None), \
                patch.object(MetaXBackend, "_find_mcsanitizer", return_value=None), \
                patch("platforms.metax.shutil.which",
                      side_effect=lambda name, path=None: {
                          "mx-smi": "/fake/bin/mx-smi",
                          "gcc": "/fake/bin/gcc",
                          "mxcc": "/fake/bin/mxcc",
                      }.get(name)), \
                patch("platforms.metax.os.path.exists", return_value=True):
            snapshot = MetaXBackend().probe()

        self.assertEqual(snapshot.platform, "metax")
        self.assertEqual(snapshot.chip, "C500")
        self.assertEqual(snapshot.chip_raw, "MXC500")
        self.assertEqual(snapshot.device_count, 2)
        self.assertEqual(snapshot.devices[0]["pci_bus_id"], "0000:08:00.0")
        self.assertEqual(snapshot.selected_device["pci_bus_id"], "0000:08:00.0")
        self.assertEqual(snapshot.selected_device["visibility"],
                         "MACA_VISIBLE_DEVICES=0")
        self.assertEqual(snapshot.versions["maca"], "3.8.2.6")
        self.assertEqual(snapshot.versions["kmd"], "2.15.9")
        self.assertEqual(snapshot.versions["torch"], "2.10.0+metax3.8.2.2")
        self.assertEqual(snapshot.tools["cucc"], "1.0.0")
        self.assertEqual(snapshot.tools["mx-smi"], "2.3.4")
        self.assertEqual(snapshot.sdk_version, "3.8.2.6")
        self.assertEqual(snapshot.compiler_version, "1.0.0")
        self.assertEqual(snapshot.as_dict()["sdk_version"], "3.8.2.6")
        self.assertEqual(snapshot.as_dict()["compiler_version"], "1.0.0")
        self.assertEqual(snapshot.ambient_env["MACA_VISIBLE_DEVICES"], "0")
        self.assertEqual(snapshot.selected_env["MACA_VISIBLE_DEVICES"], "0")
        json.dumps(snapshot.as_dict())  # serializable evidence

    def test_missing_mx_smi_is_an_environment_error(self):
        with patch.object(MetaXBackend, "prepare_env", return_value={"PATH": ""}), \
                patch("platforms.metax.shutil.which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "mx-smi not found"):
                MetaXBackend().probe()

    def test_invalid_sdk_raises(self):
        with patch.object(MetaXBackend, "prepare_env",
                          side_effect=RuntimeError("MACA_PATH does not exist: /nope")):
            with self.assertRaisesRegex(RuntimeError, "MACA_PATH"):
                MetaXBackend().probe()


class ProfileDispatchTest(unittest.TestCase):
    def test_mctracer_command_contains_wrapper_and_target(self):
        captured = {}

        def fake_profiler(command, env, spec):
            captured["command"] = command
            raw_dir = Path(command[command.index("--odname") + 1])
            (raw_dir / "kda_profile-1.json").write_text('{"trace": 1}',
                                                        encoding="utf-8")
            return 0, "", "", False

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(MetaXBackend, "prepare_env", return_value={}), \
                patch.object(MetaXBackend, "_find_tracer", return_value="/fake/mcTracer"), \
                patch.object(MetaXBackend, "_tool_version",
                             return_value="3.8.2.6-00717f5"), \
                patch.object(MetaXBackend, "_run_profiler", side_effect=fake_profiler):
            result = MetaXBackend().profile(ProfileSpec(
                tool="mctracer", command=["/bin/target", "--arg", "1"],
                output_dir=Path(tmp) / "profile"))

        command = captured["command"]
        self.assertEqual(command[0], "/fake/mcTracer")
        self.assertIn("--odname", command)
        self.assertIn("--name", command)
        self.assertEqual(command[-3:], ["/bin/target", "--arg", "1"])
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.tool_version, "3.8.2.6-00717f5")

    def test_empty_json_is_not_a_completed_trace(self):
        def fake_profiler(command, env, spec):
            raw_dir = Path(command[command.index("--odname") + 1])
            (raw_dir / "kda_profile-1.json").write_text("", encoding="utf-8")
            return 0, "", "", False

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(MetaXBackend, "prepare_env", return_value={}), \
                patch.object(MetaXBackend, "_find_tracer", return_value="/fake/mcTracer"), \
                patch.object(MetaXBackend, "_tool_version", return_value=None), \
                patch.object(MetaXBackend, "_run_profiler", side_effect=fake_profiler):
            result = MetaXBackend().profile(ProfileSpec(
                tool="mctracer", command=["/bin/target"],
                output_dir=Path(tmp) / "profile"))
        self.assertEqual(result.status, "failed")
        self.assertIn("no non-empty JSON", result.message)

    def test_stale_trace_is_not_accepted(self):
        def fake_profiler(command, env, spec):
            raw_dir = Path(command[command.index("--odname") + 1])
            trace = raw_dir / "kda_profile-old.json"
            trace.write_text('{"trace": 1}', encoding="utf-8")
            old = time.time() - 3600
            os.utime(trace, (old, old))
            return 0, "", "", False

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(MetaXBackend, "prepare_env", return_value={}), \
                patch.object(MetaXBackend, "_find_tracer", return_value="/fake/mcTracer"), \
                patch.object(MetaXBackend, "_tool_version", return_value=None), \
                patch.object(MetaXBackend, "_run_profiler", side_effect=fake_profiler):
            result = MetaXBackend().profile(ProfileSpec(
                tool="mctracer", command=["/bin/target"],
                output_dir=Path(tmp) / "profile"))
        self.assertEqual(result.status, "failed")

    def test_mctracer_timeout_is_failed_not_success(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(MetaXBackend, "prepare_env", return_value={}), \
                patch.object(MetaXBackend, "_find_tracer", return_value="/fake/mcTracer"), \
                patch.object(MetaXBackend, "_tool_version", return_value=None), \
                patch.object(MetaXBackend, "_run_profiler",
                             return_value=(124, "", "", True)):
            result = MetaXBackend().profile(ProfileSpec(
                tool="mctracer", command=["/bin/target"],
                output_dir=Path(tmp) / "p", timeout_s=0.5))
        self.assertEqual(result.status, "failed")
        self.assertEqual(result.returncode, 124)
        self.assertEqual(result.timeout_s, 0.5)

    def test_permission_error_is_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(MetaXBackend, "prepare_env", return_value={}), \
                patch.object(MetaXBackend, "_find_tracer", return_value="/fake/mcTracer"), \
                patch.object(MetaXBackend, "_tool_version", return_value=None), \
                patch.object(MetaXBackend, "_run_profiler",
                             side_effect=PermissionError("denied")):
            result = MetaXBackend().profile(ProfileSpec(
                tool="mctracer", command=["/bin/target"],
                output_dir=Path(tmp) / "p"))
        self.assertEqual(result.status, "unavailable")

    def test_timeout_kills_the_process_group(self):
        spec = ProfileSpec(tool="mctracer", command=[], output_dir=Path("."),
                           timeout_s=0.2)
        started = time.time()
        returncode, _, _, timed_out = MetaXBackend()._run_profiler(
            ["/bin/sh", "-c", "sleep 2"], {"PATH": "/usr/bin:/bin"}, spec)
        elapsed = time.time() - started
        self.assertTrue(timed_out)
        self.assertEqual(returncode, 124)
        self.assertLess(elapsed, 1.5)

    def test_missing_mcprofiler_is_manual_required(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(MetaXBackend, "prepare_env", return_value={}), \
                patch.object(MetaXBackend, "_find_mcprofiler", return_value=None):
            result = MetaXBackend().profile(ProfileSpec(
                tool="mcprofiler", command=[], output_dir=Path(tmp) / "p"))
        self.assertEqual(result.status, "manual_required")
        self.assertIn("No data was fabricated", result.message)

    def test_detected_mcprofiler_is_still_not_faked(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(MetaXBackend, "prepare_env", return_value={}), \
                patch.object(MetaXBackend, "_find_mcprofiler",
                             return_value="/fake/mcProfiler"):
            result = MetaXBackend().profile(ProfileSpec(
                tool="mcprofiler", command=[], output_dir=Path(tmp) / "p"))
        self.assertEqual(result.status, "manual_required")
        self.assertIn("does not automate", result.message)

    def test_unknown_tool_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = MetaXBackend().profile(ProfileSpec(
                tool="unknown-tool", command=[], output_dir=Path(tmp) / "p"))
        self.assertEqual(result.status, "failed")


class CommandRunnerTest(unittest.TestCase):
    def test_failure_preserves_exit_code_logs_and_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_command(["bash", "-c", "echo out; echo err >&2; exit 7"],
                                 stage="validate", log_dir=Path(tmp) / "runs" / "r1")
            self.assertEqual(result.exit_code, 7)
            self.assertFalse(result.timed_out)
            record = json.loads((Path(tmp) / "runs" / "r1" / "command.json").read_text())
            self.assertEqual(record["exit_code"], 7)
            self.assertEqual(record["stage"], "validate")
            self.assertEqual(record["cwd"], str(Path.cwd()))
            self.assertIn("out", (Path(tmp) / "runs" / "r1" / "stdout.log").read_text())
            self.assertIn("err", (Path(tmp) / "runs" / "r1" / "stderr.log").read_text())

    def test_explicit_cwd_is_recorded_resolved(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_command(["bash", "-c", "true"], stage="build",
                        log_dir=Path(tmp) / "logs", cwd=tmp)
            record = json.loads((Path(tmp) / "logs" / "command.json").read_text())
            self.assertEqual(record["cwd"], str(Path(tmp).resolve()))

    def test_missing_executable_reports_127(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_command(["/definitely/not/a/binary"], stage="build",
                                 log_dir=Path(tmp) / "logs")
            self.assertEqual(result.exit_code, 127)


class CliTest(unittest.TestCase):
    def test_run_without_command_is_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(kda.main(["run", "--stage", "build",
                                       "--log-dir", tmp]), 2)

    def test_empty_remainder_is_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit) as raised:
                kda.main(["run", "--stage", "build", "--log-dir", tmp, "--"])
            self.assertEqual(raised.exception.code, 2)

    def test_mctracer_profile_needs_a_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(kda.main(["profile", "--tool", "mctracer",
                                       "--output-dir", tmp]), 2)

    def test_profile_backend_error_returns_environment_exit(self):
        backend = MagicMock()
        backend.profile.side_effect = RuntimeError("MACA_PATH does not exist")
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(kda, "get_backend", return_value=backend):
            out = Path(tmp) / "p"
            code = kda.main(["profile", "--tool", "mcprofiler",
                             "--output-dir", str(out)])
            payload = json.loads((out / "profile.json").read_text())
        self.assertEqual(code, 3)
        self.assertEqual(payload["status"], "unavailable")
        self.assertIn("MACA_PATH", payload["message"])

    def test_clock_command_writes_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "clock.json"
            backend = MagicMock()
            backend.clock.return_value = ClockSnapshot(
                timestamp="2026-12-05T00:00:00Z",
                devices=({"index": "4", "xcore_mhz": 1125},),
                selected_device={"index": "4", "xcore_mhz": 1125,
                                 "visibility": "CUDA_VISIBLE_DEVICES=4"})
            with patch.object(kda, "get_backend", return_value=backend):
                code = kda.main(["clock", "--output", str(output)])
            payload = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(payload["selected_device"]["xcore_mhz"], 1125)

    def test_clock_backend_error_returns_environment_exit(self):
        backend = MagicMock()
        backend.clock.side_effect = RuntimeError("mx-smi not found")
        with patch.object(kda, "get_backend", return_value=backend):
            code = kda.main(["clock"])
        self.assertEqual(code, 3)


class RunEvidenceTest(unittest.TestCase):
    def _run(self, tmp: str, *extra: str, command: list[str] | None = None) -> int:
        backend = MagicMock()
        backend.prepare_env.return_value = dict(os.environ)
        argv = ["run", "--stage", "validate", "--log-dir",
                str(Path(tmp) / "logs"), *extra]
        if command is not None:
            argv.append("--")
            argv.extend(command)
        with patch.object(stage_runner, "get_backend", return_value=backend):
            return kda.main(argv)

    def test_valid_json_and_artifact_are_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = Path(tmp) / "correctness.json"
            binary = Path(tmp) / "runner"
            binary.write_bytes(b"binary")
            code = self._run(
                tmp, "--expect-json", str(result), "--artifact", str(binary),
                command=["bash", "-c",
                         f'printf \'%s\' \'{{"pass": true}}\' > "{result}"'])
            record = json.loads((Path(tmp) / "logs" / "artifacts.json").read_text())
        self.assertEqual(code, 0)
        by_path = {item["path"]: item for item in record["artifacts"]}
        self.assertTrue(by_path[str(result.resolve())]["json_valid"])
        self.assertTrue(by_path[str(result.resolve())]["fresh"])
        self.assertEqual(by_path[str(binary.resolve())]["size"], 6)
        self.assertEqual(by_path[str(binary.resolve())]["sha256"],
                         hashlib.sha256(b"binary").hexdigest())

    def test_stale_declared_json_fails_with_evidence_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = Path(tmp) / "correctness.json"
            result.write_text('{"pass": true}', encoding="utf-8")
            old = time.time() - 10.0
            os.utime(result, (old, old))
            code = self._run(tmp, "--expect-json", str(result),
                             command=["bash", "-c", "true"])
            record = json.loads((Path(tmp) / "logs" / "artifacts.json").read_text())
        self.assertEqual(code, 5)
        self.assertFalse(record["artifacts"][0]["fresh"])
        self.assertIn("stale", record["artifacts"][0]["json_error"])

    def test_invalid_json_fails_with_evidence_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = Path(tmp) / "bad.json"
            result.write_text("{not json", encoding="utf-8")
            code = self._run(tmp, "--expect-json", str(result),
                             command=["bash", "-c", "true"])
            record = json.loads((Path(tmp) / "logs" / "artifacts.json").read_text())
        self.assertEqual(code, 5)
        self.assertFalse(record["artifacts"][0]["json_valid"])
        self.assertIn("JSONDecodeError", record["artifacts"][0]["json_error"])

    def test_missing_artifact_fails_with_evidence_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = self._run(tmp, "--expect-json", "missing.json",
                             command=["bash", "-c", "true"])
            record = json.loads((Path(tmp) / "logs" / "artifacts.json").read_text())
        self.assertEqual(code, 5)
        self.assertFalse(record["artifacts"][0]["exists"])
        self.assertEqual(record["artifacts"][0]["json_error"], "missing")

    def test_command_failure_wins_over_evidence_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = self._run(tmp, "--expect-json", "missing.json",
                             command=["bash", "-c", "exit 7"])
        self.assertEqual(code, 7)

    def test_relative_path_resolves_against_command_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = self._run(
                tmp, "--cwd", tmp, "--expect-json", "result.json",
                command=["bash", "-c",
                         f'printf \'%s\' \'{{"ok": true}}\' > "{tmp}/result.json"'])
            record = json.loads((Path(tmp) / "logs" / "artifacts.json").read_text())
        self.assertEqual(code, 0)
        self.assertTrue(record["artifacts"][0]["json_valid"])
        self.assertTrue(record["artifacts"][0]["fresh"])
        self.assertEqual(record["artifacts"][0]["path"],
                         str(Path(tmp, "result.json").resolve()))

    def test_no_evidence_flags_keeps_default_behavior(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = self._run(tmp, command=["bash", "-c", "true"])
            exists = (Path(tmp) / "logs" / "artifacts.json").exists()
        self.assertEqual(code, 0)
        self.assertFalse(exists)

    def test_stage_environment_is_injected(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "stage_env.txt"
            code = self._run(tmp, command=[
                "bash", "-c",
                f'printf "%s|%s|%s|%s" "$KDA_STAGE" "$KDA_LOG_DIR" '
                f'"$KDA_PLATFORM" "$KDA_ROOT" > "{output}"'])
            text = output.read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertEqual(
            text, f"validate|{Path(tmp, 'logs').resolve()}|metax|"
                  f"{kda.KDA_ROOT}")

    def test_stage_environment_overrides_inherited_kda_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "kda_root.txt"
            with patch.dict(os.environ, {"KDA_ROOT": "/stale/kda"}):
                code = self._run(tmp, command=[
                    "bash", "-c",
                    f'printf "%s" "$KDA_ROOT" > "{output}"'])
            text = output.read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertEqual(text, str(kda.KDA_ROOT))


if __name__ == "__main__":
    unittest.main()
