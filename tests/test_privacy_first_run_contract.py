"""Privacy-first installation, onboarding, portal, and reset contracts."""

from __future__ import annotations

import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parent.parent


class PrivacyFirstRunContract(unittest.TestCase):
    def test_setup_requires_privacy_consent_before_inventory(self):
        setup = (REPO / ".claude" / "commands" / "setup.md").read_text(encoding="utf-8")
        consent = setup.find("Privacy and network consent")
        inventory = setup.find("Glob with `documents/**/*`")

        self.assertGreaterEqual(consent, 0)
        self.assertGreater(inventory, consent)
        for phrase in (
            "model provider",
            "Do not scan",
            "explicit consent",
            "public Git remote",
            "gh repo view",
            "visibility cannot be verified",
            "portal source",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, setup)

    def test_public_docs_disclose_cloud_processing_and_detach_remote(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        setup = (REPO / "SETUP.md").read_text(encoding="utf-8")
        security = (REPO / "SECURITY.md").read_text(encoding="utf-8")
        combined = readme + "\n" + setup + "\n" + security

        self.assertNotIn("The job search that runs on your machine", readme)
        self.assertNotIn("documents never leave the machine by design", security)
        self.assertNotIn("Commit your personalization to your fork", setup)
        self.assertIn("model provider", combined)
        self.assertIn("git -C ai-job-search remote remove origin", combined)
        self.assertIn("tracked template files become personal", combined)
        self.assertNotIn("bun install\n", setup)
        self.assertIn("bun install --frozen-lockfile", setup)

    def test_all_live_portals_are_opt_in(self):
        portal_skills = sorted((REPO / ".agents" / "skills").glob("*/SKILL.md"))
        portal_skills = [path for path in portal_skills if path.parent.name != "job-search"]
        self.assertEqual(len(portal_skills), 6)
        for path in portal_skills:
            text = path.read_text(encoding="utf-8")
            with self.subTest(portal=path.parent.name):
                self.assertIn("enabled: false", text)
        linkedin = (REPO / ".agents" / "skills" / "linkedin-search" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("explicit", linkedin.lower())
        self.assertIn("terms", linkedin.lower())

    def test_reset_previews_and_covers_every_personal_data_class(self):
        reset = (REPO / ".claude" / "commands" / "reset.md").read_text(encoding="utf-8")
        for phrase in (
            "profile",
            "documents",
            "generated",
            "state",
            "RESET",
            "documents/private/",
            "documents/postings/",
            "documents/interview/",
            "job_search_tracker.csv",
            "salary_data.json",
            "job_scraper/seen_jobs.json",
            "job_scraper/notion_sync.json",
            "gmail_sync/",
            "reports/",
            "upskill/",
            "CLAUDE.md",
            "cv/main_example.tex",
            "04-job-evaluation.md",
            "search-queries.md",
            "symlink",
            "tools/reset_personal_data.py",
            "--plan",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, reset)
        self.assertNotIn("Bash `rm`", reset)
        self.assertNotIn("rm -", reset)
        self.assertNotIn("native file read/edit/delete operations", reset)


if __name__ == "__main__":
    unittest.main()