"""The documented pytest command collects only the KDA suite."""

from __future__ import annotations

import configparser
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class PytestBoundaryTest(unittest.TestCase):
    def test_testpaths_is_the_kda_suite(self):
        config = configparser.ConfigParser()
        self.assertTrue((ROOT / "pytest.ini").is_file())
        config.read(ROOT / "pytest.ini", encoding="utf-8")
        self.assertEqual(config["pytest"]["testpaths"].strip(), "tests rsi/tests platforms/tests")

    def test_skills_are_not_collected(self):
        config = configparser.ConfigParser()
        config.read(ROOT / "pytest.ini", encoding="utf-8")
        ignored = config["pytest"]["norecursedirs"].split()
        self.assertIn("skills", ignored)

    def test_documented_commands_name_the_suite(self):
        claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("python3 -m pytest -q", claude)
        self.assertIn("rsi/tests", claude)


if __name__ == "__main__":
    unittest.main()
