"""Contracts for the Hermes adapter over canonical job-search workflows."""

from __future__ import annotations

import re
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
ADAPTER = REPO / ".agents" / "skills" / "job-search" / "SKILL.md"
COMMANDS = REPO / ".claude" / "commands"


class JobSearchAdapterContract(unittest.TestCase):
    def test_every_canonical_command_is_routed(self):
        adapter = ADAPTER.read_text(encoding="utf-8")
        canonical = sorted(path.stem for path in COMMANDS.glob("*.md"))

        self.assertTrue(canonical)
        for command in canonical:
            with self.subTest(command=command):
                self.assertRegex(adapter, rf"`{re.escape(command)}(?:`|\s)")

    def test_skill_backed_routes_remain_explicit(self):
        adapter = ADAPTER.read_text(encoding="utf-8")

        self.assertIn(".claude/skills/job-scraper/SKILL.md", adapter)
        self.assertIn(".claude/skills/upskill/SKILL.md", adapter)


if __name__ == "__main__":
    unittest.main()
