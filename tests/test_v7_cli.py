"""Tests for the v7 device, clock-handshake and window-floor inputs.

No GPU is required: the backend is mocked and the handshake markers live in a
temporary directory.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from platforms.metax import DEVICE_ENV_KEYS  # noqa: E402
from runtime_env import apply_device, device_env, wait_for_marker  # noqa: E402

import kda  # noqa: E402
import stage_runner  # noqa: E402
from platforms.base import ClockSnapshot  # noqa: E402


def snapshot(selected=True) -> ClockSnapshot:
    return ClockSnapshot(
        timestamp="2026-12-05T00:00:00Z",
        devices=({"index": "4", "xcore_mhz": 1125},),
        selected_device=({"index": "4", "xcore_mhz": 1125,
                          "visibility": "CUDA_VISIBLE_DEVICES=4"}
                         if selected else None),
    )


class DeviceTest(unittest.TestCase):
    def test_apply_device_overrides_both_visibility_variables(self):
        env = apply_device(
            {"CUDA_VISIBLE_DEVICES": "7", "MACA_VISIBLE_DEVICES": "7",
             "KEEP": "1"}, 4)
        self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "4")
        self.assertEqual(env["MACA_VISIBLE_DEVICES"], "4")
        self.assertEqual(env["KEEP"], "1")

    def test_apply_device_none_preserves_the_environment(self):
        env = {"CUDA_VISIBLE_DEVICES": "7"}
        self.assertEqual(apply_device(env, None), env)

    def test_device_env_sets_and_restores(self):
        saved = {key: os.environ.get(key) for key in DEVICE_ENV_KEYS}
        try:
            for key in DEVICE_ENV_KEYS:
                os.environ[key] = "7"
            with device_env(4):
                for key in DEVICE_ENV_KEYS:
                    self.assertEqual(os.environ[key], "4")
            for key in DEVICE_ENV_KEYS:
                self.assertEqual(os.environ[key], "7")
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


class ClockHandshakeTest(unittest.TestCase):
    def test_wait_for_marker_returns_when_the_file_exists(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "ready"
            marker.touch()
            wait_for_marker(marker, timeout=0.1)

    def test_wait_for_marker_times_out(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(TimeoutError):
                wait_for_marker(Path(tmp) / "missing", timeout=0.05)

    def test_clock_samples_after_a_fresh_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            ready = Path(tmp) / "ready"
            release = Path(tmp) / "go"
            output = Path(tmp) / "clock.json"
            backend = MagicMock()
            backend.clock.return_value = snapshot()
            timer = threading.Timer(0.05, ready.touch)
            timer.start()
            try:
                with patch.object(kda, "get_backend", return_value=backend):
                    code = kda.main([
                        "clock", "--device", "4", "--wait-for", str(ready),
                        "--release", str(release), "--output", str(output)])
            finally:
                timer.cancel()
            payload = json.loads(output.read_text(encoding="utf-8"))
            released = release.exists()
        self.assertEqual(code, 0)
        self.assertTrue(released)
        self.assertEqual(payload["selected_device"]["xcore_mhz"], 1125)

    def test_clock_rejects_a_preexisting_wait_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            ready = Path(tmp) / "ready"
            ready.touch()
            release = Path(tmp) / "go"
            backend = MagicMock()
            backend.clock.return_value = snapshot()
            with patch.object(kda, "get_backend", return_value=backend):
                code = kda.main([
                    "clock", "--device", "4", "--wait-for", str(ready),
                    "--release", str(release)])
            released = release.exists()
            backend.clock.assert_not_called()
        self.assertEqual(code, 3)
        self.assertFalse(released)

    def test_clock_rejects_a_preexisting_release_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "go"
            release.touch()
            backend = MagicMock()
            with patch.object(kda, "get_backend", return_value=backend):
                code = kda.main([
                    "clock", "--device", "4",
                    "--wait-for", str(Path(tmp) / "missing"),
                    "--release", str(release), "--timeout", "0.05"])
            backend.clock.assert_not_called()
        self.assertEqual(code, 3)

    def test_clock_timeout_does_not_release(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "go"
            backend = MagicMock()
            backend.clock.return_value = snapshot()
            with patch.object(kda, "get_backend", return_value=backend):
                code = kda.main([
                    "clock", "--device", "4",
                    "--wait-for", str(Path(tmp) / "missing"),
                    "--release", str(release), "--timeout", "0.05"])
            released = release.exists()
        self.assertEqual(code, 3)
        self.assertFalse(released)

    def test_clock_accepts_a_marker_created_after_fresh_after(self):
        with tempfile.TemporaryDirectory() as tmp:
            ready = Path(tmp) / "ready"
            release = Path(tmp) / "go"
            output = Path(tmp) / "clock.json"
            backend = MagicMock()
            backend.clock.return_value = snapshot()
            now = time.time()
            ready.touch()
            os.utime(ready, (now, now))
            with patch.object(kda, "get_backend", return_value=backend):
                code = kda.main([
                    "clock", "--device", "4", "--wait-for", str(ready),
                    "--release", str(release), "--fresh-after",
                    str(now - 1.0), "--output", str(output)])
            payload = json.loads(output.read_text(encoding="utf-8"))
            released = release.exists()
            backend.clock.assert_called_once()
        self.assertEqual(code, 0)
        self.assertTrue(released)
        self.assertEqual(payload["selected_device"]["xcore_mhz"], 1125)

    def test_clock_rejects_a_marker_older_than_fresh_after(self):
        with tempfile.TemporaryDirectory() as tmp:
            ready = Path(tmp) / "ready"
            release = Path(tmp) / "go"
            backend = MagicMock()
            backend.clock.return_value = snapshot()
            now = time.time()
            ready.touch()
            os.utime(ready, (now - 10.0, now - 10.0))
            with patch.object(kda, "get_backend", return_value=backend):
                code = kda.main([
                    "clock", "--device", "4", "--wait-for", str(ready),
                    "--release", str(release), "--fresh-after",
                    str(now - 1.0)])
            released = release.exists()
            backend.clock.assert_not_called()
        self.assertEqual(code, 3)
        self.assertFalse(released)

    def test_clock_rejects_a_stale_release_marker_with_fresh_after(self):
        with tempfile.TemporaryDirectory() as tmp:
            release = Path(tmp) / "go"
            backend = MagicMock()
            now = time.time()
            release.touch()
            os.utime(release, (now - 10.0, now - 10.0))
            with patch.object(kda, "get_backend", return_value=backend):
                code = kda.main([
                    "clock", "--device", "4",
                    "--wait-for", str(Path(tmp) / "missing"),
                    "--release", str(release), "--fresh-after",
                    str(now - 1.0), "--timeout", "0.05"])
            backend.clock.assert_not_called()
        self.assertEqual(code, 3)

    def test_clock_rejects_an_unresolved_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            backend = MagicMock()
            backend.clock.return_value = snapshot(selected=False)
            with patch.object(kda, "get_backend", return_value=backend):
                code = kda.main([
                    "clock", "--device", "4",
                    "--output", str(Path(tmp) / "clock.json")])
        self.assertEqual(code, 3)


class RunDeviceTest(unittest.TestCase):
    def test_run_pins_visibility_and_records_kda_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "env.txt"
            backend = MagicMock()
            backend.prepare_env.return_value = dict(os.environ)
            argv = [
                "run", "--stage", "validate",
                "--log-dir", str(Path(tmp) / "logs"),
                "--cwd", tmp, "--device", "4",
                "--", "bash", "-c",
                f'printf "%s:%s" "$CUDA_VISIBLE_DEVICES" "$KDA_DEVICE" '
                f'> "{output}"',
            ]
            with patch.object(stage_runner, "get_backend", return_value=backend):
                code = kda.main(argv)
            text = output.read_text(encoding="utf-8")
        self.assertEqual(code, 0)
        self.assertEqual(text, "4:4")

    def test_window_floor_without_check_is_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = kda.main([
                "run", "--stage", "benchmark",
                "--log-dir", str(Path(tmp) / "logs"),
                "--window-floor-ms", "2.0",
                "--", "bash", "-c", "true"])
        self.assertEqual(code, 2)

    def test_window_floor_below_the_schema_is_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(SystemExit) as raised:
                kda.main([
                    "run", "--stage", "benchmark",
                    "--log-dir", str(Path(tmp) / "logs"),
                    "--check-benchmark", "--window-floor-ms", "0.1",
                    "--", "bash", "-c", "true"])
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
