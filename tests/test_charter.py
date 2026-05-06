"""Tests for project charter files and approval gate helpers."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from core import charter


class CharterTests(unittest.TestCase):
    def test_project_charter_files_are_created(self) -> None:
        with TemporaryDirectory() as tmp:
            summary = charter.ensure_project_charter(
                "alpha app",
                memory_root=Path(tmp),
            )

            self.assertEqual(summary.status, charter.STATUS_DRAFT)
            for filename in charter.CHARTER_FILES:
                with self.subTest(filename=filename):
                    self.assertTrue((summary.project_dir / filename).exists())

    def test_hrm_template_includes_attendance_payroll_and_roles_sections(self) -> None:
        with TemporaryDirectory() as tmp:
            summary = charter.ensure_project_charter("hrm", memory_root=Path(tmp))
            requirements = (summary.project_dir / "PRODUCT_REQUIREMENTS.md").read_text(
                encoding="utf-8"
            )

            self.assertIn("attendance logs", requirements)
            self.assertIn("payroll-ready summaries", requirements)
            self.assertIn("roles/permissions", requirements)

    def test_status_can_move_to_review_and_approved(self) -> None:
        with TemporaryDirectory() as tmp:
            charter.set_status("hrm", charter.STATUS_UNDER_REVIEW, memory_root=Path(tmp))
            self.assertEqual(
                charter.get_status("hrm", memory_root=Path(tmp)),
                charter.STATUS_UNDER_REVIEW,
            )

            charter.set_status("hrm", charter.STATUS_APPROVED, memory_root=Path(tmp))
            self.assertTrue(charter.is_approved("hrm", memory_root=Path(tmp)))

    def test_serious_hrm_implementation_requires_approved_charter(self) -> None:
        self.assertTrue(
            charter.requires_approved_charter(
                "Implement attendance logs and payroll-ready summaries",
                project_name="hrm",
            )
        )
        self.assertFalse(
            charter.requires_approved_charter(
                "Summarize open HRM questions",
                project_name="hrm",
            )
        )


if __name__ == "__main__":
    unittest.main()
