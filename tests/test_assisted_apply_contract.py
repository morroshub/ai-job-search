"""Public contract for supervised, user-visible application filling."""

from __future__ import annotations

import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parent.parent
WORKFLOW = REPO / ".claude" / "commands" / "assisted-apply.md"
ADAPTER = REPO / ".agents" / "skills" / "job-search" / "SKILL.md"


class AssistedApplyContract(unittest.TestCase):
    def test_workflow_requires_visible_computer_use_and_manual_submission(self):
        text = WORKFLOW.read_text(encoding="utf-8")

        for requirement in (
            "visible browser",
            "`computer_use`",
            "handshake",
            "`capture`",
            "exact element",
            "`set_value`",
            "recapture",
            "must not submit",
            "user performs the final submission",
            "documents/private/application-profile.md",
        ):
            with self.subTest(requirement=requirement):
                self.assertIn(requirement, text)

        self.assertIn('Never use focus-dependent global `type` or `key`', text)
        self.assertIn("stop and ask the user to complete that control manually", text)

    def test_public_workflow_delegates_region_and_delivery_to_user_configuration(self):
        combined = "\n".join(
            (
                WORKFLOW.read_text(encoding="utf-8"),
                ADAPTER.read_text(encoding="utf-8"),
            )
        ).lower()

        self.assertIn("configured location policy", combined)
        self.assertIn("hardcoded country, city, or remote-work assumption", combined)
        self.assertIn("channel already configured and approved by the user", combined)

    def test_adapter_routes_assisted_apply_and_private_profile_is_ignored(self):
        adapter = ADAPTER.read_text(encoding="utf-8")
        gitignore = (REPO / ".gitignore").read_text(encoding="utf-8")
        readme = (REPO / "README.md").read_text(encoding="utf-8")

        self.assertIn("assisted-apply", adapter)
        self.assertIn("user-visible-window handshake", adapter)
        self.assertIn("documents/private/**", gitignore)
        self.assertIn("**`/assisted-apply <URL>`**", readme)


if __name__ == "__main__":
    unittest.main()
