"""Behavioral contracts for the portable personal-data reset helper."""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "reset_personal_data.py"
TEMPLATE = REPO / "tools" / "reset_templates" / "profile" / "CLAUDE.md.template"


class ResetPersonalDataContract(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory(prefix="reset-contract-")
        self.root = Path(self.tempdir.name)
        (self.root / "documents" / "private").mkdir(parents=True)
        (self.root / "documents" / "private" / "cv.txt").write_text(
            "personal cv", encoding="utf-8"
        )
        (self.root / "job_scraper").mkdir()
        (self.root / "job_scraper" / "seen_jobs.json").write_text(
            '{"seen": {}}', encoding="utf-8"
        )
        (self.root / "CLAUDE.md").write_text("personal profile", encoding="utf-8")
        portal = self.root / ".agents" / "skills" / "example-search"
        portal.mkdir(parents=True)
        (portal / "SKILL.md").write_text(
            "---\nname: example-search\n"
            "enabled: true  # opt in during /setup before /scrape may contact this service\n"
            "---\n",
            encoding="utf-8",
        )

    def tearDown(self):
        self.tempdir.cleanup()

    def run_reset(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(self.root), *arguments],
            capture_output=True,
            text=True,
            check=False,
        )

    def preview(self) -> dict[str, object]:
        result = self.run_reset("--scope", "all", "--preview", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def load_module(self):
        spec = importlib.util.spec_from_file_location("reset_personal_data", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        self.assertIsNotNone(spec.loader)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        return module

    def test_preview_is_read_only_and_covers_profile_documents_and_state(self):
        plan = self.preview()
        paths = {operation["path"] for operation in plan["operations"]}

        self.assertIn("CLAUDE.md", paths)
        self.assertIn("documents/private/cv.txt", paths)
        self.assertIn("job_scraper/seen_jobs.json", paths)
        self.assertIn(".agents/skills/example-search/SKILL.md", paths)
        self.assertEqual(
            (self.root / "documents" / "private" / "cv.txt").read_text(
                encoding="utf-8"
            ),
            "personal cv",
        )
        self.assertRegex(plan["plan_id"], r"^[0-9a-f]{64}$")
        self.assertTrue(
            any("outside the repository" in warning for warning in plan["warnings"])
        )

    def test_generated_preview_discloses_external_output_boundary(self):
        result = self.run_reset("--scope", "generated", "--preview", "--json")

        self.assertEqual(result.returncode, 0, result.stderr)
        warnings = json.loads(result.stdout)["warnings"]
        self.assertEqual(len(warnings), 1)
        self.assertIn("outside the repository", warnings[0])

    def test_generated_preview_covers_both_supported_cover_name_conventions(self):
        covers = self.root / "cover_letters"
        covers.mkdir()
        (covers / "cover_example.tex").write_text("stock", encoding="utf-8")
        (covers / "cover_company.tex").write_text("personal", encoding="utf-8")
        (covers / "Cover_Legacy.pdf").write_bytes(b"personal")

        module = self.load_module()
        result = self.run_reset("--scope", "generated", "--preview", "--json")

        self.assertEqual(module.GENERATED_COVER_PATTERNS, ("cover_*", "Cover_*"))
        self.assertEqual(result.returncode, 0, result.stderr)
        paths = {operation["path"] for operation in json.loads(result.stdout)["operations"]}
        self.assertIn("cover_letters/cover_company.tex", paths)
        self.assertIn("cover_letters/Cover_Legacy.pdf", paths)
        self.assertNotIn("cover_letters/cover_example.tex", paths)

    def test_preview_rejects_symlinks_without_touching_the_target(self):
        outside = Path(self.tempdir.name) / "outside.txt"
        outside.write_text("keep", encoding="utf-8")
        link = self.root / "documents" / "private" / "external-link.txt"
        try:
            link.symlink_to(outside)
        except OSError as error:
            self.skipTest(f"symlinks unavailable: {error}")

        result = self.run_reset("--scope", "documents", "--preview", "--json")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("symlink", result.stderr.lower())
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep")

    def test_user_readmes_and_untracked_gitkeep_are_reset(self):
        private = self.root / "documents" / "private"
        (private / "README.md").write_text("personal notes", encoding="utf-8")
        (private / "README.txt").write_text("personal notes", encoding="utf-8")
        (private / ".gitkeep").write_text("user-owned", encoding="utf-8")
        tracked_marker = self.root / "documents" / "cv" / ".gitkeep"
        tracked_marker.parent.mkdir(parents=True)
        tracked_marker.write_text("", encoding="utf-8")

        result = self.run_reset("--scope", "documents", "--preview", "--json")

        self.assertEqual(result.returncode, 0, result.stderr)
        paths = {operation["path"] for operation in json.loads(result.stdout)["operations"]}
        self.assertIn("documents/private/README.md", paths)
        self.assertIn("documents/private/README.txt", paths)
        self.assertIn("documents/private/.gitkeep", paths)
        self.assertNotIn("documents/cv/.gitkeep", paths)

    def test_apply_fails_closed_if_parent_is_replaced_after_validation(self):
        module = self.load_module()
        victim = self.root / "documents" / "private" / "cv.txt"
        outside_temp = tempfile.TemporaryDirectory(prefix="reset-outside-")
        self.addCleanup(outside_temp.cleanup)
        outside = Path(outside_temp.name)
        outside_victim = outside / "cv.txt"
        outside_victim.write_text("personal cv", encoding="utf-8")
        original_safe_path = module.safe_path
        replaced = False

        def replace_parent(repo: Path, relative: str) -> Path:
            nonlocal replaced
            result = original_safe_path(repo, relative)
            if relative == "documents/private/cv.txt" and not replaced:
                moved = self.root / "documents" / "private-moved"
                victim.parent.rename(moved)
                try:
                    victim.parent.symlink_to(outside, target_is_directory=True)
                except OSError as error:
                    moved.rename(victim.parent)
                    self.skipTest(f"directory symlinks unavailable: {error}")
                replaced = True
            return result

        operation = module.Operation(
            "delete", "documents/private/cv.txt", module.sha256_bytes(b"personal cv")
        )
        with mock.patch.object(module, "safe_path", side_effect=replace_parent):
            with self.assertRaises(module.ResetError):
                module.apply_operations(self.root, [operation])

        self.assertEqual(outside_victim.read_text(encoding="utf-8"), "personal cv")

    @unittest.skipUnless(os.name == "nt", "Windows directory-handle contract")
    def test_windows_parent_guard_detects_directory_replacement(self):
        module = self.load_module()
        parent = self.root / "documents" / "private"
        moved = parent.with_name("private-moved")

        with self.assertRaises((OSError, module.ResetError)):
            with module._parent(self.root, "documents/private/cv.txt"):
                parent.rename(moved)

        self.assertTrue((moved / "cv.txt").is_file())

    def test_execute_requires_exact_confirmation_and_unchanged_plan(self):
        plan = self.preview()
        wrong = self.run_reset(
            "--scope",
            "all",
            "--execute",
            "--confirmation",
            "RESET",
            "--plan",
            "0" * 64,
            "--json",
        )
        self.assertNotEqual(wrong.returncode, 0)
        self.assertTrue((self.root / "documents" / "private" / "cv.txt").exists())

        changed = self.root / "documents" / "private" / "new.txt"
        changed.write_text("appeared after preview", encoding="utf-8")
        stale = self.run_reset(
            "--scope",
            "all",
            "--execute",
            "--confirmation",
            "RESET",
            "--plan",
            plan["plan_id"],
            "--json",
        )
        self.assertNotEqual(stale.returncode, 0)
        self.assertTrue(changed.exists())

    def test_execute_restores_templates_disables_portals_and_deletes_confirmed_files(self):
        plan = self.preview()
        result = self.run_reset(
            "--scope",
            "all",
            "--execute",
            "--confirmation",
            "RESET",
            "--plan",
            plan["plan_id"],
            "--json",
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "reset")
        self.assertEqual(
            (self.root / "CLAUDE.md").read_text(encoding="utf-8"),
            TEMPLATE.read_text(encoding="utf-8"),
        )
        portal = self.root / ".agents" / "skills" / "example-search" / "SKILL.md"
        self.assertIn(
            "enabled: false  # opt in during /setup before /scrape may contact this service",
            portal.read_text(encoding="utf-8"),
        )
        self.assertIn(
            b"enabled: false  # opt in during /setup before /scrape may contact this service\r\n",
            portal.read_bytes(),
        )
        self.assertFalse((self.root / "documents" / "private" / "cv.txt").exists())
        self.assertFalse((self.root / "job_scraper" / "seen_jobs.json").exists())

    def test_reset_snapshots_match_the_public_profile_templates(self):
        module = self.load_module()

        for relative in module.PROFILE_TARGETS:
            with self.subTest(path=relative):
                live = (REPO / relative).read_text(encoding="utf-8")
                snapshot = (module.TEMPLATE_ROOT / f"{relative}.template").read_text(
                    encoding="utf-8"
                )
                self.assertEqual(snapshot, live)

    def test_clean_public_profile_has_no_reset_operations(self):
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--repo",
                str(REPO),
                "--scope",
                "profile",
                "--preview",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["operations"], [])


if __name__ == "__main__":
    unittest.main()
