"""Static regression checks for security-critical GitHub Actions workflow invariants."""
from pathlib import Path

WORKFLOW = Path(".github/workflows/agent-loop.yml").read_text(encoding="utf-8")

def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"WORKFLOW SAFETY FAILURE: {message}")

selector = WORKFLOW.index("name: Validate target selector before using credentials")
checkout = WORKFLOW.index("name: Checkout target project without submodules")
fetch = WORKFLOW.index('fetch --no-tags --no-recurse-submodules --depth=1 origin "$TARGET_REF"')
branch = WORKFLOW.index('git -C target checkout -B "$TARGET_REF" FETCH_HEAD')
artifact = WORKFLOW.index("name: Ensure diagnostic report exists")
upload = WORKFLOW.index("name: Upload review report and patch")

require(selector < checkout < fetch < branch, "validate target before credentialed fetch and create the branch directly")
require("git -C target checkout --detach FETCH_HEAD" not in WORKFLOW, "detached checkout must not be used")
require('git -C target branch -M "$TARGET_REF"' not in WORKFLOW, "detached branch rename must not return")
require('TARGET_REPOSITORY: knkimon-lang/mupen64plus-libretro-nx' in WORKFLOW, "credentialed target repository must be pinned")
require('if [[ "$TARGET_REPOSITORY" != "knkimon-lang/mupen64plus-libretro-nx" ]]' in WORKFLOW, "reject untrusted repository overrides")
require('git check-ref-format --branch "$TARGET_REF"' in WORKFLOW, "validate target branch syntax")
require('if [[ "$TARGET_REF" == "develop" || "$TARGET_REF" == "master" ]]' in WORKFLOW, "protect develop and master")
require(artifact < upload, "create a diagnostic report before artifact upload")
require('report.write_text(json.dumps(payload' in WORKFLOW, "write fallback report when agent never starts")
require('default: "auto"' in WORKFLOW, "NVIDIA model must default to live auto-selection")
require("def validate_nvidia_model() -> str:" in Path("scripts/orchestrator.py").read_text(encoding="utf-8"), "model preflight must select and return an exact model")
require("STUDIO_AI_NVIDIA_PREFLIGHT_OK" in Path("scripts/orchestrator.py").read_text(encoding="utf-8"), "model must pass a live chat-completion smoke test")
require("PREFERRED_NVIDIA_MODELS" in Path("scripts/orchestrator.py").read_text(encoding="utf-8"), "maintain an explicit model priority list")
require("GLideN64/src/Graphics/ObjectHandle.h" in WORKFLOW and "GLideN64/src/Graphics/ObjectHandle.cpp" in WORKFLOW, "C++ repair context must include the authoritative ObjectHandle declaration and implementation")
require("Open verified-cycle PR and enable conditional auto-merge" in WORKFLOW, "verified completion must be published through a gated PR")
require('elif [[ "$report_decision" == "limit_reached" ]]' in WORKFLOW, "a verified cycle boundary may merge only after its checks pass")
require('gh pr merge "$pr_number" --repo "$TARGET_REPOSITORY" --auto --squash --delete-branch' in WORKFLOW, "completion merge must wait for repository-required checks")


CONTINUATION = Path(".github/workflows/continue-cycle.yml").read_text(encoding="utf-8")
CONTROLLER = Path("scripts/continue_cycle.py").read_text(encoding="utf-8")
require("workflow_run:" in CONTINUATION and 'workflows: ["Studio_ai Autonomous Cycle"]' in CONTINUATION, "completed autonomous runs must trigger continuation controller")
require("max_cycles" in CONTROLLER and "cycle<maximum<=10" in CONTROLLER, "continuation must enforce finite cycle budget")
require('((decision=="blocked" and failed_checks) or (decision=="error" and patch_nonempty)) and repair_ref is not None' in CONTROLLER, "blocked/error runs may resume only from a published isolated checkpoint")
require('if not repair_mode and (decision!="limit_reached" or int(report.get("completed_steps",0))<1)' in CONTROLLER, "ordinary continuation requires verified progress")
require("MANDATORY REPAIR CYCLE" in CONTROLLER, "repair continuation must prioritize inherited failures")
require('if [[ "$report_decision" == "blocked" ]]' in WORKFLOW, "blocked runs without diffs must publish a repair checkpoint")
require("wait_for_cycle_merge" in CONTROLLER, "next cycle must wait for the prior verified PR to merge")
require("timeout-minutes: 330" in WORKFLOW, "agent runtime must leave room for bounded recovery")
require("github.run_id" in WORKFLOW and "cancel-in-progress: false" in WORKFLOW, "independent dispatched runs must not replace a pending run")
require("gh pr view" in WORKFLOW and "idempotent attempts" in WORKFLOW, "PR publication must be retried idempotently")
require("timeout-minutes: 350" in CONTINUATION, "merge continuation must have a bounded recovery window")
require("retry {attempt+1}/5" in CONTROLLER and "15*60" in CONTROLLER, "GitHub API and delayed PR publication must be retried")
require("temporary.replace(destination)" in Path("scripts/orchestrator.py").read_text(encoding="utf-8"), "cycle reports must be atomically checkpointed")
require("write_report(report)" in Path("scripts/orchestrator.py").read_text(encoding="utf-8"), "initial and per-step checkpoints must be persisted")
require("expected_targets_sha256" in Path("scripts/orchestrator.py").read_text(encoding="utf-8"), "N64 writable paths must be pinned to the reviewed allowlist")
require("CYCLE_BUDGET_EXHAUSTED" in Path("scripts/orchestrator.py").read_text(encoding="utf-8"), "model and test execution must obey a global cycle budget")
require("oldest active autonomous cycle" in WORKFLOW, "only one active cycle may enter model execution")
require("already active; bootstrap dispatch was skipped" in Path(".github/workflows/bootstrap-cycle.yml").read_text(encoding="utf-8"), "bootstrap must not launch a duplicate active cycle")
require("verified tasks are ready for the next cycle" in Path("scripts/orchestrator.py").read_text(encoding="utf-8"), "a tested cycle boundary must be non-failing so the merge gate can run")
require('target_base_ref' in WORKFLOW and 'prior_cycle_summary' in WORKFLOW, "continuation must preserve stable merge base and task history")

print("Workflow safety invariants: PASS")
