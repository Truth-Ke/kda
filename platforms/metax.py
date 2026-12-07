"""MetaX (MACA / C500-class) platform backend.

The only MetaX-specific implementation of PlatformBackend. It hides mx-smi
parsing, cu-bridge path discovery, environment merging and profiling tool
delivery behind three methods. It does not know about operators, kernels,
build systems or benchmark semantics.
"""

from __future__ import annotations

import os
import platform as host_platform
import re
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

from .base import ClockSnapshot, EnvironmentSnapshot, ProfileResult, ProfileSpec

DEFAULT_MACA_PATH = "/opt/maca"
TOOL_TIMEOUT_S = 30.0
PATH_ENV_KEYS = ("MACA_PATH", "CUCC_PATH", "CUDA_PATH", "PATH", "LD_LIBRARY_PATH")
DEVICE_ENV_KEYS = ("CUDA_VISIBLE_DEVICES", "MACA_VISIBLE_DEVICES")
ENV_KEYS = PATH_ENV_KEYS + DEVICE_ENV_KEYS
CLOCK_GPU_RE = re.compile(r"^GPU#(\d+)\s+(\S+)\s+([0-9a-fA-F:.]+)\s*$")
CLOCK_VALUE_RE = re.compile(r"^(XCORE|MC|VPUE|VPUD)\s*:\s*(\d+)\s*MHz\s*$")
CLOCK_IDLE_MAX_MHZ = 500
CLOCK_BOOST_MIN_MHZ = 900


def clock_state(mhz: float) -> str:
    """Classifies an XCORE reading into the benchmark-state bands.

    C500 XCORE idles around 428 MHz and ramps through 600-1125 MHz under
    load; exact equality is too strict. Readings at or above 900 MHz are
    boost, at or below 500 MHz idle, and the ramp between them intermediate.
    """
    if mhz <= CLOCK_IDLE_MAX_MHZ:
        return "idle"
    if mhz >= CLOCK_BOOST_MIN_MHZ:
        return "boost"
    return "intermediate"


@dataclass(frozen=True)
class ToolRun:
    """Outcome of a probe command, with streams and status kept apart."""

    stdout: str
    stderr: str
    returncode: int | None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.returncode == 0

    @property
    def output(self) -> str:
        return self.stdout + self.stderr


def _prepend_unique(existing: str, entries: Sequence[str]) -> str:
    """Adds entries at the front of a path list so merged paths take precedence.

    Original entries are kept, never removed. Empty entries are ignored.
    """
    parts = [part for part in existing.split(os.pathsep) if part]
    for entry in reversed([entry for entry in entries if entry]):
        if entry not in parts:
            parts.insert(0, entry)
    return os.pathsep.join(parts)


class MetaXBackend:
    name = "metax"

    # ------------------------------------------------------------------
    # Environment
    # ------------------------------------------------------------------

    def prepare_env(self, base_env: Mapping[str, str]) -> Mapping[str, str]:
        """Returns a new environment with MetaX paths merged in.

        Explicit MACA_PATH/CUCC_PATH/CUDA_PATH values win over defaults. PATH
        and LD_LIBRARY_PATH are extended, never replaced, so the caller's
        environment stays reproducible. Raises RuntimeError with a precise
        message when the SDK or compiler cannot be found.
        """
        env = dict(base_env)

        explicit_maca = env.get("MACA_PATH")
        if explicit_maca:
            maca = explicit_maca
            if not os.path.isdir(maca):
                raise RuntimeError(f"MACA_PATH does not exist: {maca}")
        elif os.path.isdir(DEFAULT_MACA_PATH):
            maca = DEFAULT_MACA_PATH
        else:
            raise RuntimeError(
                "MACA_PATH is not set and /opt/maca does not exist; "
                "set MACA_PATH to the MXMACA install directory")

        explicit_bridge = env.get("CUCC_PATH")
        bridge = explicit_bridge or os.path.join(maca, "tools", "cu-bridge")
        if explicit_bridge and not os.path.isdir(bridge):
            raise RuntimeError(f"CUCC_PATH does not exist: {bridge}")
        cucc = os.path.join(bridge, "bin", "cucc")
        if not os.path.exists(cucc):
            raise RuntimeError(f"cucc not found at {cucc}; check CUCC_PATH or the MXMACA install")

        explicit_cuda = env.get("CUDA_PATH")
        if explicit_cuda and not os.path.isdir(explicit_cuda):
            raise RuntimeError(f"CUDA_PATH does not exist: {explicit_cuda}")
        cuda = explicit_cuda or bridge

        env["MACA_PATH"] = maca
        env["CUCC_PATH"] = bridge
        env["CUDA_PATH"] = cuda

        path_entries = [os.path.join(bridge, "bin"), os.path.join(maca, "bin")]
        for optional in (os.path.join(maca, "mxgpu_llvm", "bin"),
                         os.path.join(bridge, "tools")):
            if os.path.isdir(optional):
                path_entries.append(optional)
        env["PATH"] = _prepend_unique(env.get("PATH", ""), path_entries)

        lib_entries = []
        for optional in (os.path.join(maca, "lib"),
                         os.path.join(maca, "ompi", "lib"),
                         os.path.join(maca, "mxgpu_llvm", "lib")):
            if os.path.isdir(optional):
                lib_entries.append(optional)
        env["LD_LIBRARY_PATH"] = _prepend_unique(env.get("LD_LIBRARY_PATH", ""),
                                                 lib_entries)
        return env

    # ------------------------------------------------------------------
    # Probe
    # ------------------------------------------------------------------

    def probe(self) -> EnvironmentSnapshot:
        """Identifies the device, SDK, compilers and profiling tools.

        Raises RuntimeError when mx-smi cannot identify a usable device or the
        SDK paths are invalid. An unavailable or unrecognized device list is a
        probe failure, not a silent zero-device snapshot.
        """
        env = self.prepare_env(os.environ)
        mx_smi = shutil.which("mx-smi", path=env.get("PATH", ""))
        if mx_smi is None:
            raise RuntimeError(
                "mx-smi not found in the merged PATH; cannot identify MetaX devices")

        listing = self._run([mx_smi, "-L"], env)
        if not listing.ok:
            detail = listing.error or listing.stderr.strip() or f"exit {listing.returncode}"
            raise RuntimeError(f"mx-smi -L failed: {detail}")
        try:
            chip_raw, devices = self._parse_devices(listing.stdout)
        except ValueError as exc:
            raise RuntimeError(f"mx-smi -L: {exc}") from exc
        if chip_raw is None or not devices:
            raise RuntimeError("mx-smi -L reported no MetaX devices")
        chip = self._normalize_chip(chip_raw)
        device_count = len(devices)

        version_text = self._run([mx_smi, "--show-version"], env)
        versions = self._parse_versions(version_text.output if version_text.ok else "")

        torch_run = self._run(
            [sys.executable, "-c", "import torch; print(torch.__version__)"], env,
            timeout=60)
        torch_version = torch_run.stdout.strip() if torch_run.ok else None

        gcc_path = shutil.which("gcc", path=env.get("PATH", ""))
        gcc_run = self._run([gcc_path, "--version"], env) if gcc_path else None
        gcc_version = self._first_line(gcc_run.stdout) if gcc_run and gcc_run.ok else None

        versions.update({
            "torch": torch_version or None,
            "python": host_platform.python_version(),
            "gcc": gcc_version,
        })

        maca = env["MACA_PATH"]
        bridge = env["CUCC_PATH"]
        mxcc = (shutil.which("mxcc", path=env.get("PATH", ""))
                or os.path.join(maca, "mxgpu_llvm", "bin", "mxcc"))
        tools = {
            "cucc": self._tool_version(os.path.join(bridge, "bin", "cucc"), env),
            "mxcc": self._tool_version(mxcc, env),
            "mcTracer": self._tool_version(self._find_tracer(env), env, flag="--help"),
            "mcProfiler": self._find_mcprofiler(env),
            "mcSanitizer": self._find_mcsanitizer(maca),
            "mx-smi": self._tool_version(mx_smi, env),
        }

        ambient_env = {key: os.environ[key] for key in ENV_KEYS if key in os.environ}
        selected_env = {key: env[key] for key in ENV_KEYS if key in env}
        return EnvironmentSnapshot(
            platform=self.name,
            chip=chip,
            chip_raw=chip_raw,
            device_count=device_count,
            versions=versions,
            tools=tools,
            ambient_env=ambient_env,
            selected_env=selected_env,
            devices=devices,
            selected_device=self._select_device(devices, ambient_env),
            sdk_version=versions.get("maca"),
            compiler_version=tools.get("cucc"),
        )

    def clock(self) -> ClockSnapshot:
        """Reads the current XCORE/MC/VPU clocks for every visible GPU.

        The clock is a benchmark-state signal, not a kernel property: C500
        XCORE is 428 MHz idle and 1125 MHz under load, so a ratio measured
        across a state change is not comparable. The caller records the
        clock before and after a workload and rejects ratios that span a
        state change.
        """
        env = self.prepare_env(os.environ)
        mx_smi = shutil.which("mx-smi", path=env.get("PATH", ""))
        if mx_smi is None:
            raise RuntimeError(
                "mx-smi not found in the merged PATH; cannot read clocks")
        listing = self._run([mx_smi, "--show-clock"], env)
        if not listing.ok:
            detail = (listing.error or listing.stderr.strip()
                      or f"exit {listing.returncode}")
            raise RuntimeError(f"mx-smi --show-clock failed: {detail}")
        try:
            devices = self._parse_clock(listing.stdout)
        except ValueError as exc:
            raise RuntimeError(f"mx-smi --show-clock: {exc}") from exc
        ambient_env = {key: os.environ[key] for key in ENV_KEYS
                       if key in os.environ}
        return ClockSnapshot(
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            devices=devices,
            selected_device=self._select_clock_device(devices, ambient_env),
        )

    # ------------------------------------------------------------------
    # Profiling
    # ------------------------------------------------------------------

    def profile(self, spec: ProfileSpec) -> ProfileResult:
        """Collects raw profiling evidence without faking success.

        mcTracer is wrapped around the target command and its output is
        validated. mcProfiler is detected and reported as manual_required
        because the first version does not automate its collection interface.
        A profiling failure is returned as a ProfileResult, never raised as a
        kernel failure.
        """
        output_dir = Path(spec.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        tool = spec.tool.lower()
        if tool == "mctracer":
            return self._profile_mctracer(spec, output_dir)
        if tool == "mcprofiler":
            return self._profile_mcprofiler(spec, output_dir)
        return ProfileResult(status="failed", output_dir=output_dir,
                             message=f"unknown profiling tool: {spec.tool}",
                             timeout_s=spec.timeout_s)

    def _profile_mctracer(self, spec: ProfileSpec, output_dir: Path) -> ProfileResult:
        env = self.prepare_env(os.environ)
        tracer = self._find_tracer(env)
        if not tracer:
            return ProfileResult(
                status="unavailable", output_dir=output_dir,
                message="mcTracer not found or not executable in the MXMACA install",
                timeout_s=spec.timeout_s)

        raw_dir = (output_dir / "raw").resolve()
        raw_dir.mkdir(parents=True, exist_ok=True)
        tool_version = self._tool_version(tracer, env, flag="--help")
        command = [tracer, "--odname", str(raw_dir), "--name", "kda_profile",
                   *spec.command]

        started_at = time.time()
        try:
            returncode, stdout, stderr, timed_out = self._run_profiler(
                command, env, spec)
        except OSError as exc:
            self._write_profile_log(output_dir, command, spec, returncode=None,
                                    stdout="", stderr=str(exc))
            return ProfileResult(
                status="unavailable", output_dir=output_dir,
                message=f"mcTracer could not be started: {exc}",
                tool_version=tool_version, timeout_s=spec.timeout_s)

        self._write_profile_log(output_dir, command, spec, returncode=returncode,
                                stdout=stdout, stderr=stderr)
        if timed_out:
            return ProfileResult(
                status="failed", output_dir=output_dir, returncode=124,
                message=(f"mcTracer did not finish within {spec.timeout_s:.0f} s; "
                         "its RPC endpoint or counter access may be unavailable"),
                tool_version=tool_version, timeout_s=spec.timeout_s)

        artifacts = self._new_trace_files(raw_dir, started_at)
        if returncode == 0 and artifacts:
            return ProfileResult(
                status="completed", output_dir=output_dir, returncode=0,
                message=(f"{len(artifacts)} non-empty JSON trace file(s) in "
                         f"{raw_dir}"),
                tool_version=tool_version, timeout_s=spec.timeout_s)

        stderr_tail = "\n".join(stderr.strip().splitlines()[-5:])
        detail = ("mcTracer produced no non-empty JSON trace newer than this "
                  "attempt")
        if stderr_tail:
            detail = f"{detail}. {stderr_tail}"
        return ProfileResult(
            status="failed", output_dir=output_dir, returncode=returncode,
            message=detail, tool_version=tool_version, timeout_s=spec.timeout_s)

    def _profile_mcprofiler(self, spec: ProfileSpec, output_dir: Path) -> ProfileResult:
        env = self.prepare_env(os.environ)
        executable = self._find_mcprofiler(env)
        if not executable:
            message = ("mcProfiler is not installed in this environment; "
                       "hardware-counter metrics are unavailable (N/A). "
                       "No data was fabricated.")
        else:
            message = (f"mcProfiler detected at {executable}; the first version "
                       "does not automate its collection interface. Follow the "
                       "installed tool manual and attach its report under this "
                       "directory. No data was fabricated.")
        return ProfileResult(status="manual_required", output_dir=output_dir,
                             message=message, timeout_s=spec.timeout_s)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _run(command: Sequence[str], env: Mapping[str, str],
             timeout: float = TOOL_TIMEOUT_S) -> ToolRun:
        try:
            proc = subprocess.run(list(command), env=dict(env), capture_output=True,
                                  text=True, timeout=timeout)
        except FileNotFoundError as exc:
            return ToolRun("", "", None, f"not found: {exc}")
        except PermissionError as exc:
            return ToolRun("", "", None, f"not executable: {exc}")
        except subprocess.TimeoutExpired:
            return ToolRun("", "", None, f"timed out after {timeout:.0f} s")
        except OSError as exc:
            return ToolRun("", "", None, str(exc))
        return ToolRun(proc.stdout or "", proc.stderr or "", proc.returncode)

    @staticmethod
    def _first_line(text: str) -> str | None:
        for line in text.splitlines():
            if line.strip():
                return line.strip()
        return None

    def _tool_version(self, executable: str | None, env: Mapping[str, str],
                      flag: str = "--version") -> str | None:
        if not executable or not os.path.exists(executable):
            return None
        run = self._run([executable, flag], env)
        if not run.ok:
            return None
        for line in run.output.splitlines():
            match = re.search(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z]+)?", line)
            if match:
                return match.group(0)
        return self._first_line(run.output)

    @staticmethod
    def _normalize_chip(chip_raw: str | None) -> str | None:
        """Maps the mx-smi model string to the Task Contract vocabulary."""
        if chip_raw is None:
            return None
        aliases = {"MXC500": "C500", "MXC550": "C550"}
        return aliases.get(chip_raw, chip_raw)

    @staticmethod
    def _parse_devices(text: str) -> tuple[str | None, tuple[dict[str, str], ...]]:
        devices: dict[int, dict[str, str]] = {}
        unrecognized: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            match = re.match(r"^GPU#(\d+)\s+(\S+)\s+(.*)$", line)
            if not match:
                unrecognized.append(line)
                continue
            index = int(match.group(1))
            model = match.group(2)
            rest = match.group(3)
            if "not available" in rest.lower() or "unavailable" in rest.lower():
                raise ValueError(f"GPU#{index} is not available: {line}")
            uuid_match = re.search(r"UUID:\s*([^\s)]+)", rest)
            if uuid_match is None:
                raise ValueError(f"GPU#{index} has no UUID and is not usable: {line}")
            bus_match = re.search(
                r"\b([0-9a-fA-F]{4}:[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-9a-fA-F])\b",
                rest)
            entry = {
                "index": str(index),
                "model": model,
                "pci_bus_id": bus_match.group(1) if bus_match else "",
                "uuid": uuid_match.group(1),
            }
            if index in devices and devices[index]["model"] != model:
                raise ValueError(
                    f"GPU#{index} reported with two models: "
                    f"{devices[index]['model']} and {model}")
            devices[index] = entry
        if not devices:
            if unrecognized:
                raise ValueError(f"unrecognized output: {unrecognized[0]}")
            return None, ()
        models = sorted({entry["model"] for entry in devices.values()})
        chip = models[0] if len(models) == 1 else "mixed"
        return chip, tuple(devices[index] for index in sorted(devices))

    @staticmethod
    def _select_device(devices: tuple[dict[str, str], ...],
                       ambient_env: Mapping[str, str]) -> dict[str, str] | None:
        """Maps the visibility filter to the physical device the runtime sees.

        A single numeric or UUID token selects that device. No filter selects
        device 0, the runtime default. A multi-device filter is left
        unresolved because the first logical device depends on the runtime's
        order, which the probe cannot observe without executing device code.
        When both visibility variables are set they must name the same
        physical device; otherwise the selection is ambiguous and unresolved.
        The contract spelling (CUDA_VISIBLE_DEVICES) is recorded as
        `visibility`, and both variables stay in `visibility_vars`.
        """
        by_index = {entry["index"]: entry for entry in devices}
        by_uuid = {entry["uuid"]: entry for entry in devices}
        filters: list[tuple[str, str, dict[str, str]]] = []
        for name in DEVICE_ENV_KEYS:
            if name not in ambient_env:
                continue
            tokens = [token.strip() for token in ambient_env[name].split(",")
                      if token.strip()]
            if len(tokens) != 1:
                return None
            entry = by_index.get(tokens[0]) or by_uuid.get(tokens[0])
            if entry is None:
                return None
            filters.append((name, ambient_env[name], entry))
        if not filters:
            selected = dict(by_index.get("0", devices[0])) if devices else None
            if selected is not None:
                selected["visibility"] = "unset"
                selected["visibility_vars"] = {}
            return selected
        if len({entry["pci_bus_id"] for _, _, entry in filters}) > 1:
            return None
        name, value, entry = filters[0]
        selected = dict(entry)
        selected["visibility"] = f"{name}={value}"
        selected["visibility_vars"] = {
            key: ambient_env[key] for key in DEVICE_ENV_KEYS
            if key in ambient_env
        }
        return selected

    @staticmethod
    def _parse_clock(text: str) -> tuple[dict[str, str | int], ...]:
        """Parses `mx-smi --show-clock` into per-GPU clock records.

        The output is a sequence of `GPU#<n> <model> <pci>` blocks with
        `XCORE/MC/VPUE/VPUD : <mhz> MHz` lines. A GPU without an XCORE value
        is malformed evidence, not a zero clock.
        """
        devices: list[dict[str, str | int]] = []
        current: dict[str, str | int] | None = None
        for raw_line in text.splitlines():
            line = raw_line.strip()
            match = CLOCK_GPU_RE.match(line)
            if match:
                current = {
                    "index": match.group(1),
                    "model": match.group(2),
                    "pci_bus_id": match.group(3),
                }
                devices.append(current)
                continue
            match = CLOCK_VALUE_RE.match(line)
            if match and current is not None:
                name = match.group(1).lower()
                mhz = int(match.group(2))
                current[f"{name}_mhz"] = mhz
                if name == "xcore":
                    current["xcore_state"] = clock_state(mhz)
        if not devices:
            raise ValueError("no GPU clock blocks recognized")
        missing = [device["index"] for device in devices
                   if "xcore_mhz" not in device]
        if missing:
            raise ValueError(f"no XCORE clock for GPU(s) {missing}")
        return tuple(devices)

    @staticmethod
    def _select_clock_device(devices: tuple[dict[str, str | int], ...],
                             ambient_env: Mapping[str, str]) -> dict[str, str | int] | None:
        """Resolves the visibility filter for the clock snapshot.

        Only numeric indexes and PCI bus ids can be matched against
        `mx-smi --show-clock`, which carries no UUIDs; a UUID filter is left
        unresolved. This is a clock-state convenience, not device provenance;
        the probe's `selected_device` remains the provenance source.
        """
        for name in DEVICE_ENV_KEYS:
            token = ambient_env.get(name, "").strip()
            if not token:
                continue
            if "," in token:
                return None
            selected = next((entry for entry in devices
                             if entry["index"] == token
                             or entry["pci_bus_id"] == token), None)
            if selected is None:
                return None
            item = dict(selected)
            item["visibility"] = f"{name}={token}"
            return item
        selected = next((entry for entry in devices if entry["index"] == "0"),
                        devices[0])
        item = dict(selected)
        item["visibility"] = "unset"
        return item

    @staticmethod
    def _parse_versions(text: str) -> dict[str, str | None]:
        versions: dict[str, str | None] = {}
        for key, pattern in (("maca", r"MACA\s*:\s*(\S+)"),
                             ("kmd", r"KMD\s*:\s*(\S+)"),
                             ("bios", r"BIOS\s*:\s*(\S+)")):
            match = re.search(pattern, text)
            versions[key] = match.group(1) if match else None
        return versions

    @staticmethod
    def _find_tracer(env: Mapping[str, str]) -> str | None:
        candidate = shutil.which("mcTracer", path=env.get("PATH", ""))
        if candidate:
            return candidate
        fallback = os.path.join(env.get("MACA_PATH", ""), "bin", "mcTracer")
        return fallback if os.path.isfile(fallback) and os.access(fallback, os.X_OK) \
            else None

    @staticmethod
    def _find_mcprofiler(env: Mapping[str, str]) -> str | None:
        maca = env.get("MACA_PATH", "")
        candidates = [
            shutil.which("mcProfiler", path=env.get("PATH", "")),
            "/opt/mcProfiler-linux/mcProfiler",
            os.path.join(maca, "bin", "mcProfiler"),
            os.path.join(maca, "tools", "mcProfiler", "bin", "mcProfiler"),
            os.path.join(maca, "tools", "mcProfiler", "mcProfiler"),
            os.path.join(maca, "restricted", "Tools", "mcProfiler",
                         "mcProfiler-ubuntu18.04", "mcProfiler"),
        ]
        return next((path for path in candidates if path and os.path.exists(path)), None)

    @staticmethod
    def _find_mcsanitizer(maca: str) -> str | None:
        candidate = os.path.join(maca, "tools", "mcSanitizer", "bin", "mcSanitizer")
        return candidate if os.path.exists(candidate) else None

    def _run_profiler(self, command: Sequence[str], env: Mapping[str, str],
                      spec: ProfileSpec) -> tuple[int, str, str, bool]:
        """Runs mcTracer in its own process group; kills the group on timeout."""
        proc = subprocess.Popen(
            list(command), cwd=spec.cwd, env=dict(env),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True)
        try:
            stdout, stderr = proc.communicate(timeout=spec.timeout_s)
            return proc.returncode, stdout or "", stderr or "", False
        except subprocess.TimeoutExpired:
            self._terminate_process_group(proc)
            try:
                stdout, stderr = proc.communicate(timeout=5.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                stdout, stderr = "", ""
            return 124, stdout or "", stderr or "", True

    @staticmethod
    def _terminate_process_group(proc: subprocess.Popen) -> None:
        if os.name != "posix":
            proc.kill()
            return
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass

    @staticmethod
    def _new_trace_files(raw_dir: Path, started_at: float) -> list[Path]:
        artifacts: list[Path] = []
        for path in raw_dir.rglob("*"):
            if not path.is_file() or path.suffix.lower() != ".json":
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            if stat.st_mtime + 1.0 < started_at:
                continue
            if stat.st_size > 0:
                artifacts.append(path)
        return artifacts

    @staticmethod
    def _write_profile_log(output_dir: Path, command: Sequence[str],
                           spec: ProfileSpec, returncode: int | None,
                           stdout, stderr) -> None:
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", errors="replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        with open(output_dir / "profile.log", "w", encoding="utf-8") as handle:
            handle.write("$ " + " ".join(command) + "\n")
            handle.write(f"# cwd: {spec.cwd or os.getcwd()}\n")
            handle.write(f"# timeout_s: {spec.timeout_s:.1f}\n")
            handle.write(f"# exit: {returncode}\n")
            handle.write("# --- stdout ---\n" + (stdout or ""))
            handle.write("# --- stderr ---\n" + (stderr or ""))
