import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from review_contract import has_semantic_change, has_semantic_file_delta, is_duplicate_task, usable_review, valid_planner_plan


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
        incomplete = self._review_base()
        incomplete.update(decision="continue")
        self.assertFalse(usable_review(incomplete))
        complete = self._review_base()
        complete.update(
            decision="continue",
            next_instruction="Add regression coverage for stale generations",
        )
        self.assertTrue(usable_review(complete))

    def _review_base(self):
        return {
            "score": 40, "goal_met": False, "decision": "blocked",
            "completion_signal": "", "review": "Missing external device",
            "evidence": [], "unmet_requirements": ["Physical device validation unavailable"],
            "acceptance_checks": [],
        }

    def test_blocked_requires_complete_typed_contract(self):
        review = self._review_base()
        self.assertTrue(usable_review(review))
        self.assertFalse(usable_review({"decision": "blocked", "review": " "}))
        review["score"] = True
        self.assertFalse(usable_review(review))

    def test_continue_requires_complete_typed_contract(self):
        review = self._review_base()
        review.update(decision="continue", next_instruction="Add tests for stale session generations")
        self.assertTrue(usable_review(review))
        review["acceptance_checks"] = "passed"
        self.assertFalse(usable_review(review))

    def test_planner_contract_rejects_unknown_decisions_and_short_tasks(self):
        self.assertFalse(valid_planner_plan({"decision": "maybe", "next_instruction": "do it"}))
        self.assertFalse(valid_planner_plan({"decision": "continue", "next_instruction": "fix"}))
        self.assertTrue(valid_planner_plan({
            "decision": "continue",
            "next_instruction": "Add regression tests for stale session generations",
        }))
        self.assertTrue(valid_planner_plan({"decision": "blocked", "review": "Missing required external validation"}))

    def test_completion_requires_all_evidence_gates(self):
        review = {
            "decision": "complete", "goal_met": True, "score": 98, "review": "All project acceptance gates are proven.",
            "completion_signal": "STUDIO_AI_COMPLETE", "evidence": ["native tests passed"],
            "unmet_requirements": [],
            "acceptance_checks": [{"name": "tests", "passed": True, "evidence": "CI"}],
        }
        self.assertTrue(usable_review(review))
        review["acceptance_checks"][0]["passed"] = False
        self.assertFalse(usable_review(review))

    def test_semantic_delta_is_measured_per_step(self):
        before = {"a.c": "int old_value = 1;\\n", "b.c": "int stable = 2;\\n"}
        after = {"a.c": "int new_value = 1;\\n", "b.c": "int stable = 2;\\n"}
        self.assertTrue(has_semantic_file_delta(before, after))

    def test_no_change_is_not_progress_even_when_repository_has_prior_changes(self):
        snapshot = {"a.c": "int already_changed = 1;\\n"}
        self.assertFalse(has_semantic_file_delta(snapshot, snapshot))

    def test_formatting_only_step_is_not_progress(self):
        before = {"Makefile": "if [ $ok -eq 0 ]; then echo PASS; fi\\n"}
        after = {"Makefile": "if   [ $ok -eq 0 ]; then echo PASS; fi\\n"}
        self.assertFalse(has_semantic_file_delta(before, after))

    def test_file_creation_and_deletion_are_semantic(self):
        self.assertTrue(has_semantic_file_delta({}, {"new.c": "int value;\\n"},
                                                {"new.c": False}, {"new.c": True}))
        self.assertTrue(has_semantic_file_delta({"old.c": "int value;\\n"}, {},
                                                {"old.c": True}, {"old.c": False}))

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
