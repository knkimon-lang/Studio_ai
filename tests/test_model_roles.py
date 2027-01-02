import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from model_roles import ModelRoleError, select_distinct_reviewer_model


class ModelRoleTests(unittest.TestCase):
    def test_selects_first_available_distinct_preferred_model(self):
        chosen = select_distinct_reviewer_model(
            {"primary", "reviewer-b", "reviewer-c"},
            "primary",
            preferred=("reviewer-a", "reviewer-b", "reviewer-c"),
        )
        self.assertEqual(chosen, "reviewer-b")

    def test_explicit_reviewer_must_be_available_and_distinct(self):
        self.assertEqual(
            select_distinct_reviewer_model({"primary", "reviewer"}, "primary", "reviewer"),
            "reviewer",
        )
        with self.assertRaises(ModelRoleError):
            select_distinct_reviewer_model({"primary"}, "primary", "reviewer")
        with self.assertRaisesRegex(ModelRoleError, "must differ"):
            select_distinct_reviewer_model({"primary"}, "primary", "primary")

    def test_no_distinct_model_fails_closed(self):
        with self.assertRaisesRegex(ModelRoleError, "same-model self-review"):
            select_distinct_reviewer_model({"primary"}, "primary", preferred=("primary",))


if __name__ == "__main__":
    unittest.main()
