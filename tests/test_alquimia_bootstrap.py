"""Contract tests for the zero-dependency Alquimia bootstrap."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
BOOTSTRAP = REPO / "tools" / "bootstrap.ts"


class AlquimiaBootstrapContract(unittest.TestCase):
    def run_bootstrap(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bun", str(BOOTSTRAP), *args],
            cwd=REPO,
            capture_output=True,
            text=True,
            check=False,
            env=env,
        )

    @unittest.skipUnless(shutil.which("bun"), "Bun is required for bootstrap tests")
    def test_check_json_reports_portal_clis_without_writing_profiles(self):
        result = self.run_bootstrap("--check", "--json")

        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["tool"], "ai-job-search")
        self.assertEqual(payload["mode"], "check")
        self.assertFalse(payload["writes_candidate_data"])
        self.assertEqual(len(payload["portal_clis"]), 6)
        self.assertTrue(all(item["package_json"] for item in payload["portal_clis"]))
        self.assertIn("bun", payload["prerequisites"])
        self.assertIn("python", payload["prerequisites"])

    @unittest.skipUnless(shutil.which("bun"), "Bun is required for bootstrap tests")
    def test_link_hermes_registers_external_skill_directory_idempotently(self):
        with tempfile.TemporaryDirectory(prefix="fake-hermes-") as temp:
            root = Path(temp)
            state = root / "external-dirs.json"
            state.write_text("[]", encoding="utf-8")
            fake = root / "fake-hermes.ts"
            fake.write_text(
                """import { readFileSync, writeFileSync } from \"node:fs\";
const args = process.argv.slice(2);
const state = process.env.FAKE_HERMES_STATE!;
if (args.join(\" \" ) === \"config get skills.external_dirs\") {
  console.log(readFileSync(state, \"utf8\"));
  process.exit(0);
}
if (args[0] === \"config\" && args[1] === \"set\" && args[2] === \"skills.external_dirs\") {
  writeFileSync(state, args[3], \"utf8\");
  process.exit(0);
}
process.exit(2);
""",
                encoding="utf-8",
            )
            if os.name == "nt":
                wrapper = root / "hermes.cmd"
                wrapper.write_text(f'@bun "{fake}" %*\r\n', encoding="utf-8")
            else:
                wrapper = root / "hermes"
                wrapper.write_text(f'#!/bin/sh\nexec bun "{fake}" "$@"\n', encoding="utf-8")
                wrapper.chmod(0o755)

            env = os.environ.copy()
            env["HERMES_CLI"] = str(wrapper)
            env["FAKE_HERMES_STATE"] = str(state)

            first = self.run_bootstrap("--link-hermes", "--json", env=env)
            second = self.run_bootstrap("--link-hermes", "--json", env=env)

            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(second.returncode, 0, second.stderr)
            configured = json.loads(state.read_text(encoding="utf-8"))
            expected = str(REPO / ".agents" / "skills").replace("\\", "/")
            self.assertEqual(configured, [expected])
            self.assertEqual(json.loads(first.stdout)["hermes_link"]["status"], "linked")
            self.assertEqual(json.loads(second.stdout)["hermes_link"]["status"], "already-linked")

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
        workflow = (REPO / ".github" / "workflows" / "ci.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("oven-sh/setup-bun", workflow)
        self.assertIn("bun tools/bootstrap.ts --no-hermes-link --json", workflow)
        self.assertIn("bun tools/bootstrap.ts --check --json", workflow)
        self.assertIn("python -m unittest tests.test_alquimia_bootstrap -v", workflow)
        self.assertIn("ubuntu-latest", workflow)
        self.assertIn("windows-latest", workflow)
        self.assertIn("macos-latest", workflow)

    def test_portal_installs_are_locked_and_frozen(self):
        bootstrap = (REPO / "tools" / "bootstrap.ts").read_text(encoding="utf-8")
        workflow = (REPO / ".github" / "workflows" / "ci.yml").read_text(
            encoding="utf-8"
        )
        ignored = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()

        self.assertIn('Bun.spawnSync(["bun", "install", "--frozen-lockfile"]', bootstrap)
        self.assertNotIn("Python 3.10+ is required", bootstrap)
        self.assertIn("bun install --frozen-lockfile", workflow)
        self.assertNotIn("bun.lock", {line.strip() for line in ignored})
        portal_clis = sorted((REPO / ".agents" / "skills").glob("*/cli"))
        self.assertEqual(len(portal_clis), 6)
        for cli in portal_clis:
            with self.subTest(portal=cli.parent.name):
                self.assertTrue((cli / "bun.lock").is_file())


if __name__ == "__main__":
    unittest.main()
