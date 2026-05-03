"""Tests for untracked review safety exclusions."""

from __future__ import annotations

from pathlib import Path
import unittest

from core import state
from core.agents import claude


class ReviewUntrackedSafetyExclusionTests(unittest.TestCase):
    def test_allows_normal_reviewable_source_file(self) -> None:
        self.assertTrue(state._is_allowed_review_untracked_file(Path("src/app.py")))

    def test_excludes_obvious_secret_file_names(self) -> None:
        excluded_paths = [
            Path(".env"),
            Path(".env.local"),
            Path("private.pem"),
            Path("deploy.key"),
            Path("secrets.json"),
            Path("my_secret_notes.md"),
            Path("service_credentials.json"),
            Path("id_rsa"),
            Path("id_ed25519"),
        ]

        for path in excluded_paths:
            with self.subTest(path=str(path)):
                self.assertFalse(state._is_allowed_review_untracked_file(path))

    def test_excludes_secret_or_credentials_directories(self) -> None:
        excluded_paths = [
            Path("secrets/config.json"),
            Path("credentials/service.json"),
            Path("src/secret-fixtures/example.py"),
        ]

        for path in excluded_paths:
            with self.subTest(path=str(path)):
                self.assertFalse(state._is_allowed_review_untracked_file(path))


class ClaudeManualLaunchCommandTests(unittest.TestCase):
    def test_quotes_project_paths_with_spaces(self) -> None:
        self.assertEqual(
            claude.manual_launch_command("/tmp/Jarvis Project"),
            "cd '/tmp/Jarvis Project' && claude",
        )

    def test_quotes_project_paths_with_single_quotes(self) -> None:
        self.assertEqual(
            claude.manual_launch_command("/tmp/Syed's Project"),
            'cd \'/tmp/Syed\'"\'"\'s Project\' && claude',
        )


if __name__ == "__main__":
    unittest.main()
