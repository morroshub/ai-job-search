"""Regression guards for the canonical job-scraper state-path contract."""

import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
CANONICAL_STATE = "job_scraper/seen_jobs.json"


class JobScraperStateContract(unittest.TestCase):
    def test_canonical_and_legacy_personal_state_remain_ignored(self):
        ignore = (REPO / ".gitignore").read_text(encoding="utf-8")
        required = (
            "/job_scraper/seen_jobs.json",
            "/job_scraper/notion_sync.json",
            "/job_scraper/*.md",
            "**/job_scraper/seen_jobs.json",
            "**/job_scraper/notion_sync.json",
            "**/job_scraper/*.md",
        )
        for rule in required:
            with self.subTest(rule=rule):
                self.assertIn(rule, ignore)

    def test_workflows_share_repository_root_seen_jobs_path(self):
        documents = {
            "scrape": REPO / ".claude" / "skills" / "job-scraper" / "SKILL.md",
            "rank": REPO / ".claude" / "commands" / "rank.md",
            "notion-sync": REPO / ".claude" / "commands" / "notion-sync.md",
        }

        for name, path in documents.items():
            with self.subTest(workflow=name):
                self.assertIn(
                    CANONICAL_STATE,
                    path.read_text(encoding="utf-8"),
                    f"{name} must use the repository-root scraper state",
                )

        self.assertTrue(
            (REPO / "job_scraper" / ".gitkeep").is_file(),
            "the repository-root canonical state directory must be retained",
        )

    def test_ignore_rules_keep_only_reviewed_canonical_and_legacy_state_patterns(self):
        lines = {
            line.strip()
            for line in (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
        }

        for pattern in (
            "/job_scraper/seen_jobs.json",
            "/job_scraper/notion_sync.json",
            "/job_scraper/*.md",
        ):
            with self.subTest(pattern=pattern):
                self.assertIn(pattern, lines)

        legacy = {line for line in lines if line.startswith("**/job_scraper/")}
        self.assertEqual(
            legacy,
            {
                "**/job_scraper/seen_jobs.json",
                "**/job_scraper/notion_sync.json",
                "**/job_scraper/*.md",
            },
            "only the reviewed legacy personal-state paths may be depth-independent",
        )

    def test_hermes_adapter_requires_complete_scrape_workflow_and_persistence(self):
        adapter = (
            REPO / ".agents" / "skills" / "job-search" / "SKILL.md"
        ).read_text(encoding="utf-8")

        self.assertIn("full canonical workflow", adapter)
        self.assertIn("state persistence", adapter)
        self.assertIn(CANONICAL_STATE, adapter)
        self.assertIn("portal cli", adapter.lower())


if __name__ == "__main__":
    unittest.main()
