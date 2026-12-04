"""Platform backend contract and value types.

The KDA workflow owns task semantics (contract, build/validate/benchmark
commands, promotion rules). A backend owns only what is genuinely
platform-specific:

    probe()        identify devices, SDK, compilers and tools
    prepare_env()  merge the platform environment into the caller's
    profile()      collect profiling evidence with the platform tools

Build, validation and benchmark stay in the Task Contract because their
semantics are operator-specific, not platform-specific.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Protocol, Sequence


@dataclass(frozen=True)
class EnvironmentSnapshot:
    """What probe() records about one platform environment.

    chip and device_count describe the device model and count, not a unique
    device serial. ambient_env is the environment before merging; selected_env
    is the merged environment used by later commands. Every run directory
    stores this snapshot so a result can be reproduced against the same SDK,
    toolchain and device selection.
    """

    platform: str
    chip: str | None
    chip_raw: str | None
    device_count: int
    versions: Mapping[str, str | None]
    tools: Mapping[str, str | None]
    ambient_env: Mapping[str, str]
    selected_env: Mapping[str, str]

    def as_dict(self) -> dict:
        return {
            "platform": self.platform,
            "chip": self.chip,
            "chip_raw": self.chip_raw,
            "device_count": self.device_count,
            "versions": dict(self.versions),
            "tools": dict(self.tools),
            "ambient_env": dict(self.ambient_env),
            "selected_env": dict(self.selected_env),
        }


@dataclass(frozen=True)
class ProfileSpec:
    """A profiling request: which tool, which command, where to put raw data."""

    tool: str
    command: Sequence[str]
    output_dir: Path
    cwd: str | None = None
    timeout_s: float = 60.0


@dataclass(frozen=True)
class ProfileResult:
    """Outcome of a profiling attempt.

    status is one of:
      completed        raw evidence was produced and validated
      manual_required  the tool needs manual collection; the message tells the
                       operator what to attach
      unavailable      the tool is not installed or cannot be executed
      failed           the tool ran but did not produce usable evidence
    Profiling failure is never reported as kernel failure.
    """

    status: str
    output_dir: Path
    returncode: int | None = None
    message: str | None = None
    tool_version: str | None = None
    timeout_s: float | None = None


class PlatformBackend(Protocol):
    """The only polymorphic boundary in this repository."""

    name: str

    def probe(self) -> EnvironmentSnapshot:
        ...

    def prepare_env(self, base_env: Mapping[str, str]) -> Mapping[str, str]:
        ...

    def profile(self, spec: ProfileSpec) -> ProfileResult:
        ...
