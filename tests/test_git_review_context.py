"""Tests for git review context collection."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path

from core import review, state


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=str(repo),
        text=True,
        check=True,
        capture_output=True,
    )


class GitReviewContextCollectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        _git(self.repo, "init")
        _git(self.repo, "config", "user.email", "jarvis@example.test")
        _git(self.repo, "config", "user.name", "Jarvis Test")
        (self.repo / "tracked.py").write_text(
            "print('initial')\n", encoding="utf-8"
        )
        _git(self.repo, "add", "tracked.py")
        _git(self.repo, "commit", "-m", "initial")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _context(self) -> dict:
        return state.collect_project_git_review_context(str(self.repo))

    def test_staged_modified_file_is_included(self) -> None:
        (self.repo / "tracked.py").write_text(
            "print('staged modified marker')\n", encoding="utf-8"
        )
        _git(self.repo, "add", "tracked.py")

        context = self._context()

        self.assertIn("## Staged Git Diff", context["git_diff"])
        self.assertIn("staged modified marker", context["git_diff"])
        self.assertIn("tracked.py", context["staged_git_diff"])

    def test_staged_new_file_content_is_included(self) -> None:
        docs_dir = self.repo / "docs"
        docs_dir.mkdir()
        (docs_dir / "new.md").write_text(
            "# Staged New File\n\nstaged new file body marker\n",
            encoding="utf-8",
        )
        _git(self.repo, "add", "docs/new.md")

        context = self._context()

        self.assertIn("## Staged Git Diff", context["git_diff"])
        self.assertIn("new file mode", context["git_diff"])
        self.assertIn("staged new file body marker", context["git_diff"])

    def test_untracked_new_file_content_is_included(self) -> None:
        (self.repo / "notes.md").write_text(
            "# Notes\n\nuntracked body marker\n", encoding="utf-8"
        )

        context = self._context()

        self.assertIn(
            "## Untracked/New File Contents",
            context["untracked_file_contents"],
        )
        self.assertIn("### notes.md", context["untracked_file_contents"])
        self.assertIn("untracked body marker", context["untracked_file_contents"])

    def test_excluded_secret_files_are_not_included(self) -> None:
        (self.repo / ".env").write_text(
            "SECRET_TOKEN=do-not-include\n", encoding="utf-8"
        )
        (self.repo / "service_credentials.json").write_text(
            '{"token": "do-not-include"}\n', encoding="utf-8"
        )
        (self.repo / "secret_notes.md").write_text(
            "untracked-secret-marker\n", encoding="utf-8"
        )
        _git(self.repo, "add", ".env", "service_credentials.json")

        context = self._context()
        packet = context["git_diff"] + "\n" + context["untracked_file_contents"]

        self.assertNotIn("do-not-include", packet)
        self.assertNotIn("SECRET_TOKEN", packet)
        self.assertNotIn("untracked-secret-marker", packet)

    def test_review_packet_labels_staged_unstaged_and_untracked_content(self) -> None:
        (self.repo / "tracked.py").write_text(
            "print('staged marker')\n", encoding="utf-8"
        )
        _git(self.repo, "add", "tracked.py")
        (self.repo / "tracked.py").write_text(
            "print('unstaged marker')\n", encoding="utf-8"
        )
        (self.repo / "untracked.md").write_text(
            "untracked packet marker\n", encoding="utf-8"
        )

        context = self._context()
        prompt = review.build_gemini_diff_review_prompt(
            project_name="jarvis-test",
            project_path=str(self.repo),
            objective="Review current changes.",
            route={"agent": "gemini", "model": "gemini-2.5-flash"},
            codex_output="No Codex output.",
            git_context=context,
        )

        self.assertIn("## Staged Git Diff", prompt)
        self.assertIn("## Unstaged Git Diff", prompt)
        self.assertIn("## Untracked/New File Contents", prompt)
        self.assertIn("staged marker", prompt)
        self.assertIn("unstaged marker", prompt)
        self.assertIn("untracked packet marker", prompt)

    def test_current_worktree_context_changed_files_remains_compatible(self) -> None:
        (self.repo / "tracked.py").write_text(
            "print('worktree marker')\n", encoding="utf-8"
        )

        context = self._context()

        self.assertEqual(context["review_diff_source"], "working tree")
        self.assertIn("tracked.py", context["changed_files"])
        self.assertIn("## Unstaged Git Diff", context["git_diff"])
        self.assertIn("worktree marker", context["git_diff"])

    def test_commit_context_includes_git_show_diff(self) -> None:
        (self.repo / "tracked.py").write_text(
            "print('committed marker')\n", encoding="utf-8"
        )
        _git(self.repo, "add", "tracked.py")
        _git(self.repo, "commit", "-m", "bugfix")

        context = state.collect_project_git_commit_review_context(
            str(self.repo), "HEAD"
        )

        self.assertEqual(context["review_diff_source"], "commit HEAD")
        self.assertEqual(context["changed_files"], ["tracked.py"])
        self.assertIn("tracked.py", context["git_diff_stat"])
        self.assertIn("commit ", context["git_diff"])
        self.assertIn("committed marker", context["git_diff"])

    def test_range_context_includes_git_diff_range(self) -> None:
        (self.repo / "tracked.py").write_text(
            "print('range marker')\n", encoding="utf-8"
        )
        _git(self.repo, "add", "tracked.py")
        _git(self.repo, "commit", "-m", "range bugfix")

        context = state.collect_project_git_range_review_context(
            str(self.repo), "HEAD~1..HEAD"
        )

        self.assertEqual(context["review_diff_source"], "range HEAD~1..HEAD")
        self.assertEqual(context["changed_files"], ["tracked.py"])
        self.assertIn("tracked.py", context["git_diff_stat"])
        self.assertIn("range marker", context["git_diff"])

    def test_review_prompt_includes_changed_files_for_committed_diff(self) -> None:
        (self.repo / "tracked.py").write_text(
            "print('prompt commit marker')\n", encoding="utf-8"
        )
        _git(self.repo, "add", "tracked.py")
        _git(self.repo, "commit", "-m", "prompt bugfix")

        context = state.collect_project_git_commit_review_context(
            str(self.repo), "HEAD"
        )
        prompt = review.build_gemini_diff_review_prompt(
            project_name="jarvis-test",
            project_path=str(self.repo),
            objective="Review committed changes.",
            route={"agent": "gemini", "model": "gemini-3.1-pro"},
            codex_output="No Codex output.",
            git_context=context,
        )

        self.assertIn("## Review Diff Source", prompt)
        self.assertIn("commit HEAD", prompt)
        self.assertIn("## Changed Files", prompt)
        self.assertIn("- tracked.py", prompt)
        self.assertIn("prompt commit marker", prompt)


if __name__ == "__main__":
    unittest.main()
