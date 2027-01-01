import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from continue_cycle import build_next_inputs
def report():
    return {"decision":"limit_reached","completed_steps":2,"cycle_index":1,"max_cycles":5,"target_repository":"knkimon-lang/mupen64plus-libretro-nx","project_profile":"n64-netplay","target_ref":"n64-local-netplay","target_base_ref":"n64-local-netplay","goal":"Finish N64 Netplay","targets":["netplay/netplay_session.c"],"check_profile":"n64-full","steps":[{"step":1,"task":"Fix frame wraparound","checks_passed":True,"decision":"continue","changed":["netplay/netplay_session.c"]},{"step":2,"task":"Add disconnect regression","checks_passed":True,"decision":"continue","changed":["netplay/tests/test_netplay_session.c"]}]}
class ContinuationTests(unittest.TestCase):
    def test_progress_dispatches_from_result_branch(self):
        x=build_next_inputs(report(),12345,1,True,True)
        self.assertEqual(x["target_ref"],"studio-ai/cycle-12345-1")
        self.assertEqual(x["target_base_ref"],"n64-local-netplay")
        self.assertEqual(x["cycle_index"],"2")
    def test_empty_patch_reuses_current_ref(self):
        self.assertEqual(build_next_inputs(report(),12345,1,False,False)["target_ref"],"n64-local-netplay")
    def test_blocked_or_complete_does_not_chain(self):
        r=report(); r["decision"]="blocked"; self.assertIsNone(build_next_inputs(r,1,1,True,True))
        r["decision"]="complete"; self.assertIsNone(build_next_inputs(r,1,1,True,True))
    def test_zero_progress_does_not_chain(self):
        r=report(); r["completed_steps"]=0; self.assertIsNone(build_next_inputs(r,1,1,True,True))
    def test_budget_stops(self):
        r=report(); r["cycle_index"]=5; self.assertIsNone(build_next_inputs(r,1,1,True,True))
    def test_missing_pushed_branch_stops(self):
        self.assertIsNone(build_next_inputs(report(),12345,1,True,False))
    def test_protected_or_untrusted_target_stops(self):
        r=report(); r["target_ref"]="develop"; self.assertIsNone(build_next_inputs(r,1,1,False,False))
        r=report(); r["target_repository"]="bad/repo"; self.assertIsNone(build_next_inputs(r,1,1,False,False))
if __name__=="__main__": unittest.main()
