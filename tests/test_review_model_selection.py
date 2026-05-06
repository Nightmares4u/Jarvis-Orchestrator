import unittest
from core import model_registry
import cli

class TestReviewModelSelection(unittest.TestCase):
    def test_manual_override(self):
        git_context = {"git_status_short": " M core/state.py"}
        model = cli._resolve_review_model(git_context, "my-custom-model")
        self.assertEqual(model, "my-custom-model")
        
    def test_low_risk_docs(self):
        git_context = {"git_status_short": " M docs/README.md\n M docs/setup.md"}
        model = cli._resolve_review_model(git_context, None)
        self.assertIn(model, {"gemini-3-flash", "gemini-3"})
        self.assertNotEqual(model, "gemini-2.5-flash")
        
    def test_normal_code_review(self):
        git_context = {"git_status_short": " M src/utils.py"}
        model = cli._resolve_review_model(git_context, None)
        self.assertEqual(model, "gemini-3.1-pro")
        
    def test_high_risk_core_review(self):
        git_context = {"git_status_short": " M core/state.py"}
        model = cli._resolve_review_model(git_context, None)
        # Assuming gemini-3.1-pro-preview is configured as executable
        expected = "gemini-3.1-pro-preview" if model_registry.is_executable_model_for_agent("gemini", "gemini-3.1-pro-preview") else "gemini-3.1-pro"
        self.assertEqual(model, expected)

    def test_review_no_longer_defaults_to_flash_for_core(self):
        git_context = {"git_status_short": " M cli.py"}
        model = cli._resolve_review_model(git_context, None)
        self.assertNotEqual(model, "gemini-2.5-flash")

    def test_commit_changed_files_drive_model_selection(self):
        git_context = {
            "review_diff_source": "commit HEAD",
            "changed_files": ["core/state.py"],
            "git_status_short": "",
            "git_diff_stat": "",
        }
        model = cli._resolve_review_model(git_context, None)
        expected = "gemini-3.1-pro-preview" if model_registry.is_executable_model_for_agent("gemini", "gemini-3.1-pro-preview") else "gemini-3.1-pro"
        self.assertEqual(model, expected)

    def test_range_changed_files_drive_model_selection(self):
        git_context = {
            "review_diff_source": "range HEAD~1..HEAD",
            "changed_files": ["docs/README.md"],
            "git_status_short": "",
            "git_diff_stat": "",
        }
        model = cli._resolve_review_model(git_context, None)
        self.assertEqual(model, "gemini-3-flash")

if __name__ == "__main__":
    unittest.main()
