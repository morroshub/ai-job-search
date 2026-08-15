"""Tests for the generic, offline job inbox generator."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path


class GenerateInboxContract(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory(prefix="public-inbox-")
        self.root = Path(self.tempdir.name)
        self.state = self.root / "seen_jobs.json"
        self.output = self.root / "job-inbox.html"
        self.payload = {
            "seen": {
                "job-1": {
                    "title": "Security Analyst",
                    "company": "Example & Co",
                    "url": "https://example.com/jobs/1",
                    "location": "Remote Europe",
                    "portal": "example-search",
                    "date": "2026-08-01",
                    "status": "ranked",
                    "rank_score": 82,
                    "rank_verdict": "Strong Fit",
                    "rank_notes": "Strong monitoring match. Gap: cloud depth.",
                    "location_eligibility": "PASS",
                },
                "job-2": {
                    "title": "Platform Engineer",
                    "company": "Unsafe </script><script>alert(1)</script>",
                    "url": "javascript:alert(1)",
                    "location": "Hybrid",
                    "portal": "example-search",
                    "date": "2026-07-20",
                    "status": "new",
                    "rank_score": 45,
                    "rank_verdict": "Weak Fit",
                    "location_eligibility": "FLAG",
                    "location_eligibility_reason": "Hiring region is not confirmed.",
                },
            }
        }
        self.state.write_text(json.dumps(self.payload), encoding="utf-8")
        self.original = self.state.read_text(encoding="utf-8")

    def tearDown(self):
        self.tempdir.cleanup()

    def import_generator(self):
        from tools import generate_inbox

        return generate_inbox

    def test_normalizes_standard_verdicts(self):
        generator = self.import_generator()

        self.assertEqual(generator.normalize_verdict("Strong Fit"), "priority")
        self.assertEqual(generator.normalize_verdict("Good Fit"), "possible")
        self.assertEqual(generator.normalize_verdict("Weak Fit"), "stretch")
        self.assertEqual(generator.normalize_verdict("Poor Fit"), "discard")

    def test_builds_self_contained_read_only_html(self):
        generator = self.import_generator()
        jobs = generator.load_jobs(self.state)
        html = generator.build_html(jobs, self.state, self.output)

        self.assertEqual(self.state.read_text(encoding="utf-8"), self.original)
        self.assertTrue(self.output.is_file())
        self.assertNotIn("src=\"http", html)
        self.assertNotIn("href=\"https://cdn", html)
        self.assertIn("<style>", html)
        self.assertIn("<script>", html)
        self.assertIn('id="filter-text"', html)
        self.assertIn('id="filter-verdict"', html)
        self.assertIn("localStorage", html)
        self.assertIn("Open posting", html)
        self.assertNotIn(str(self.root), html)
        self.assertIn("job_scraper/seen_jobs.json", html)

    def test_escapes_embedded_script_data_and_rejects_unsafe_urls(self):
        generator = self.import_generator()
        jobs = generator.load_jobs(self.state)
        html = generator.build_html(jobs, self.state, self.output)

        self.assertNotIn("</script><script>alert(1)</script>", html)
        self.assertNotIn("javascript:alert(1)", html)
        self.assertIn("Unsafe", html)

    def test_public_output_uses_fixture_values_without_fixed_region_copy(self):
        generator = self.import_generator()
        jobs = generator.load_jobs(self.state)
        html = generator.build_html(jobs, self.state, self.output).lower()

        self.assertIn("remote europe", html)
        self.assertIn("hiring region is not confirmed", html)
        self.assertIn("ai job search inbox", html)

    def test_canonical_command_and_hermes_adapter_route_inbox(self):
        command = (
            Path(__file__).resolve().parent.parent / ".claude/commands/inbox.md"
        ).read_text(encoding="utf-8")
        adapter = (
            Path(__file__).resolve().parent.parent
            / ".agents/skills/job-search/SKILL.md"
        ).read_text(encoding="utf-8")
        readme = (Path(__file__).resolve().parent.parent / "README.md").read_text(
            encoding="utf-8"
        )

        self.assertIn("python tools/generate_inbox.py", command)
        self.assertIn("never mutates", command)
        self.assertIn("`inbox`", adapter)
        self.assertIn("**`/inbox`**", readme)


if __name__ == "__main__":
    unittest.main()
