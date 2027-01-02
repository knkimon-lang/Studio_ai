import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from review_contract import has_semantic_change, is_duplicate_task, usable_review


class ReviewContractTests(unittest.TestCase):
    def test_empty_diff_is_not_semantic(self):
        self.assertFalse(has_semantic_change(""))

    def test_whitespace_only_reflow_is_not_semantic(self):
        diff = """diff --git a/Makefile b/Makefile
--- a/Makefile
+++ b/Makefile
@@ -1,2 +1,2 @@
-if [ $$fail -eq 0 ]; then echo \"PASS\"; else echo \"FAIL\"; fi
+if   [ $$fail -eq 0 ]; then echo \"PASS\"; else echo \"FAIL\"; fi
"""
        self.assertFalse(has_semantic_change(diff))

    def test_real_token_change_is_semantic(self):
        diff = """diff --git a/session.c b/session.c
--- a/session.c
+++ b/session.c
@@ -1 +1 @@
-return NETPLAY_OK;
+return NETPLAY_ERROR;
"""
        self.assertTrue(has_semantic_change(diff))

    def test_added_behavior_is_semantic(self):
        diff = """diff --git a/session.c b/session.c
--- a/session.c
+++ b/session.c
@@ -1,0 +1 @@
-if (!session) return false;
"""
        self.assertTrue(has_semantic_change(diff))

    def test_continue_requires_next_instruction(self):
        self.assertFalse(usable_review({"decision": "continue", "review": "Needs work"}))
        self.assertTrue(usable_review({
            "decision": "continue", "next_instruction": "Add regression coverage for stale generations"
        }))

    def test_blocked_requires_explanation(self):
        self.assertFalse(usable_review({"decision": "blocked", "review": " "}))
        self.assertTrue(usable_review({"decision": "blocked", "review": "Missing external device"}))

    def test_completion_requires_all_evidence_gates(self):
        review = {
            "decision": "complete", "goal_met": True, "score": 98,
            "completion_signal": "STUDIO_AI_COMPLETE", "evidence": ["native tests passed"],
            "unmet_requirements": [],
            "acceptance_checks": [{"name": "tests", "passed": True, "evidence": "CI"}],
        }
        self.assertTrue(usable_review(review))
        review["acceptance_checks"][0]["passed"] = False
        self.assertFalse(usable_review(review))

    def test_duplicate_and_near_duplicate_tasks_are_rejected(self):
        original = "Add regression tests for stale generation packets and reject old sessions"
        self.assertTrue(is_duplicate_task(original, [original]))
        self.assertTrue(is_duplicate_task(
            "Add regression tests for stale generation packets and reject old sessions.",
            [original],
        ))
        self.assertFalse(is_duplicate_task(
            "Audit Android ARM64 linker flags and validate ELF dependencies",
            [original],
        ))

    def test_empty_task_is_rejected(self):
        self.assertTrue(is_duplicate_task("   ", []))


if __name__ == "__main__":
    unittest.main()
