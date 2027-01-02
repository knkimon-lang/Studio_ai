import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from continue_cycle import build_next_inputs


def report():
    return {
        "decision": "limit_reached",
        "completed_steps": 2,
        "cycle_index": 1,
        "max_cycles": 5,
        "target_repository": "knkimon-lang/mupen64plus-libretro-nx",
        "project_profile": "n64-netplay",
        "target_ref": "n64-local-netplay",
        "target_base_ref": "n64-local-netplay",
        "goal": "Finish N64 Netplay",
        "targets": ["netplay/netplay_session.c"],
        "check_profile": "n64-full",
        "steps": [
            {"step": 1, "task": "Fix frame wraparound", "checks_passed": True,
             "decision": "continue", "changed": ["netplay/netplay_session.c"]},
            {"step": 2, "task": "Add disconnect regression", "checks_passed": True,
             "decision": "continue", "changed": ["netplay/tests/test_netplay_session.c"]},
        ],
    }


class ContinuationTests(unittest.TestCase):
    def test_verified_cycle_dispatches_from_updated_base(self):
        result = build_next_inputs(report(), True, True)
        self.assertEqual(result["target_ref"], "n64-local-netplay")
        self.assertEqual(result["target_base_ref"], "n64-local-netplay")
        self.assertEqual(result["cycle_index"], "2")

    def test_unmerged_cycle_does_not_dispatch(self):
        self.assertIsNone(build_next_inputs(report(), True, False))

    def test_empty_patch_continues_without_pr_merge(self):
        self.assertEqual(build_next_inputs(report(), False, False)["target_ref"], "n64-local-netplay")

    def test_blocked_cycle_resumes_from_isolated_checkpoint(self):
        value = report()
        value["decision"] = "blocked"
        value["completed_steps"] = 0
        value["steps"] = [{"step": 1, "task": "Repair Android build", "checks_passed": False,
                           "check_log": "missing source file", "changed": []}]
        result = build_next_inputs(value, False, False, "studio-ai/cycle-12345-1")
        self.assertEqual(result["target_ref"], "studio-ai/cycle-12345-1")
        self.assertEqual(result["cycle_index"], "2")
        self.assertIn("MANDATORY REPAIR CYCLE", result["project_goal"])
        self.assertIn("missing source file", result["prior_cycle_summary"])

    def test_blocked_cycle_without_checkpoint_does_not_chain(self):
        value = report()
        value["decision"] = "blocked"
        self.assertIsNone(build_next_inputs(value, True, False))

    def test_semantic_no_progress_does_not_start_repair_cycle(self):
        value = report()
        value["decision"] = "blocked"
        value["completed_steps"] = 0
        value["steps"] = [{
            "step": 1,
            "task": "Run baseline tests",
            "checks_passed": False,
            "failure_kind": "semantic_progress",
            "check_log": "SEMANTIC_CHANGE_REQUIRED: formatting-only diff",
            "changed": ["netplay/tests/Makefile"],
        }]
        self.assertIsNone(build_next_inputs(
            value, True, False, "studio-ai/cycle-12345-1"
        ))

    def test_complete_does_not_chain(self):
        value = report()
        value["decision"] = "complete"
        self.assertIsNone(build_next_inputs(value, True, True))

    def test_zero_progress_does_not_chain(self):
        value = report()
        value["completed_steps"] = 0
        self.assertIsNone(build_next_inputs(value, True, True))

    def test_budget_stops(self):
        value = report()
        value["cycle_index"] = 5
        self.assertIsNone(build_next_inputs(value, True, True))

    def test_protected_or_untrusted_target_stops(self):
        value = report()
        value["target_ref"] = "develop"
        self.assertIsNone(build_next_inputs(value, True, True))
        value = report()
        value["target_repository"] = "bad/repo"
        self.assertIsNone(build_next_inputs(value, True, True))


    def test_strictly_rejects_wrong_repository_and_base(self):
        value = report()
        value["target_repository"] = "attacker/other"
        self.assertIsNone(build_next_inputs(value, False, False))
        value = report()
        value["target_base_ref"] = "develop"
        self.assertIsNone(build_next_inputs(value, False, False))

    def test_repair_branch_must_be_isolated_cycle_branch(self):
        value = report()
        value["decision"] = "blocked"
        value["steps"] = [{
            "step": 1, "task": "Repair failed build", "checks_passed": False,
            "failure_kind": "automated_checks", "check_log": "compile error",
        }]
        self.assertIsNone(build_next_inputs(value, False, False, "develop"))
        self.assertIsNone(build_next_inputs(value, False, False, "studio-ai/cycle-not-numeric"))

    def test_failed_checks_require_repair_checkpoint(self):
        value = report()
        value["decision"] = "blocked"
        value["steps"] = [{
            "step": 1, "task": "Repair failed build", "checks_passed": False,
            "failure_kind": "automated_checks", "check_log": "compile error",
        }]
        self.assertIsNone(build_next_inputs(value, False, False))
        result = build_next_inputs(value, False, False, "studio-ai/cycle-12345-1")
        self.assertIsNotNone(result)
        self.assertIn("compile error", result["prior_cycle_summary"])


if __name__ == "__main__":
    unittest.main()
