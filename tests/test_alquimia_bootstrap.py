"""Contract tests for the zero-dependency Alquimia bootstrap."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
BOOTSTRAP = REPO / "tools" / "bootstrap.ts"


class AlquimiaBootstrapContract(unittest.TestCase):
    def run_bootstrap(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bun", str(BOOTSTRAP), *args],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
        )

    @unittest.skipUnless(shutil.which("bun"), "Bun is required for bootstrap tests")
    def test_check_json_reports_portal_clis_without_writing_profiles(self):
        result = self.run_bootstrap("--check", "--json")

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["tool"], "ai-job-search")
        self.assertEqual(payload["mode"], "check")
        self.assertFalse(payload["writes_profile"])
        self.assertEqual(len(payload["portal_clis"]), 6)
        self.assertTrue(all(item["package_json"] for item in payload["portal_clis"]))
        self.assertIn("bun", payload["prerequisites"])
        self.assertIn("python", payload["prerequisites"])

    @unittest.skipUnless(shutil.which("bun"), "Bun is required for bootstrap tests")
    def test_unknown_argument_fails_closed(self):
        result = self.run_bootstrap("--not-a-real-option")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Unknown option", result.stderr)

    def test_readme_documents_alquimia_bootstrap_and_private_boundary(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        setup = (REPO / "SETUP.md").read_text(encoding="utf-8")
        combined = readme + "\n" + setup

        self.assertIn("Alquimia CLI", combined)
        self.assertIn("bun ai-job-search/tools/bootstrap.ts", combined)
        self.assertIn("/job-search setup", combined)
        self.assertIn("documents/private/", combined)
        self.assertIn("Claude Code", combined)

    def test_ci_executes_bootstrap_check_with_bun(self):
        workflow = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")

        self.assertIn("bootstrap-check:", workflow)
        self.assertIn("oven-sh/setup-bun", workflow)
        self.assertIn("bun tools/bootstrap.ts --check --json", workflow)


if __name__ == "__main__":
    unittest.main()
