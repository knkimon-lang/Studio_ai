"""Bounded continuation dispatcher for completed Studio_ai autonomous cycles."""
from __future__ import annotations
import json, os, random, re, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from typing import Any
API="https://api.github.com"
EXPECTED_TARGET="knkimon-lang/mupen64plus-libretro-nx"
WORKFLOW="agent-loop.yml"
CYCLE_BRANCH=re.compile(r"^studio-ai/cycle-[0-9]+-[0-9]+$")
def api_request(token:str,method:str,path:str,payload:dict|None=None):
    body=None if payload is None else json.dumps(payload).encode()
    req=urllib.request.Request(API+path,data=body,method=method,headers={"Accept":"application/vnd.github+json","Authorization":f"Bearer {token}","X-GitHub-Api-Version":"2022-11-28",**({"Content-Type":"application/json"} if body is not None else {})})
    for attempt in range(6):
        try:
            with urllib.request.urlopen(req,timeout=45) as response:
                raw=response.read(100000)
                return response.status,json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            if exc.code==404:
                return 404,None
            detail=exc.read(2000).decode("utf-8","replace")
            if exc.code not in {408,429,500,502,503,504} or attempt==5:
                raise RuntimeError(f"GitHub API HTTP {exc.code}: {detail}") from exc
            retry=exc.headers.get("Retry-After","")
            delay=min(60,int(retry)) if retry.isdigit() else min(60,2**attempt+random.random())
            print(f"GitHub API transient HTTP {exc.code}; retry {attempt+1}/5 in {delay:.1f}s.")
            time.sleep(delay)
        except (urllib.error.URLError,TimeoutError) as exc:
            if attempt==5:
                raise RuntimeError(f"GitHub API connection failed after retries: {exc}") from exc
            delay=min(60,2**attempt+random.random())
            print(f"GitHub API connection interruption; retry {attempt+1}/5 in {delay:.1f}s.")
            time.sleep(delay)
    raise RuntimeError("GitHub API retry budget exhausted.")
def build_next_inputs(report:dict[str,Any],patch_nonempty:bool,cycle_merged:bool,repair_ref:str|None=None)->dict[str,str]|None:
    decision=report.get("decision")
    failed_checks=any(
        isinstance(item, dict) and item.get("checks_passed") is False
        and item.get("failure_kind", "automated_checks") != "semantic_progress"
        for item in report.get("steps", [])
    )
    repair_mode=((decision=="blocked" and failed_checks) or (decision=="error" and patch_nonempty)) and repair_ref is not None
    if not repair_mode and (decision!="limit_reached" or int(report.get("completed_steps",0))<1):return None
    if patch_nonempty and not cycle_merged and not repair_mode:return None
    cycle=int(report.get("cycle_index",1)); maximum=int(report.get("max_cycles",5))
    if not 1<=cycle<maximum<=10:return None
    repo=report.get("target_repository"); profile=report.get("project_profile")
    base=report.get("target_base_ref","n64-local-netplay")
    if repo!=EXPECTED_TARGET or profile!="n64-netplay" or base!="n64-local-netplay":return None
    current=report.get("target_ref",base)
    if current!=base and not CYCLE_BRANCH.fullmatch(current):return None
    if repair_mode and not CYCLE_BRANCH.fullmatch(repair_ref or ""):return None
    previous=report.get("prior_cycle_summary","")
    try:history=json.loads(previous) if previous else {}
    except (TypeError,json.JSONDecodeError):history={}
    tasks=history.get("completed_tasks",[]) if isinstance(history,dict) else []
    if not isinstance(tasks,list):tasks=[]
    for item in report.get("steps",[]):
        if not isinstance(item,dict) or item.get("checks_passed") is not True or item.get("decision")=="blocked":continue
        task=str(item.get("task","")).strip()
        if task:tasks.append({"cycle":cycle,"step":int(item.get("step",0)),"task":task[:600],"changed":[str(p) for p in item.get("changed",[])[:20]]})
    tasks=tasks[-40:]
    last_step=next((x for x in reversed(report.get("steps",[])) if isinstance(x,dict) and x.get("checks_passed") is False),{})
    last_cycle={"cycle":cycle,"decision":decision,"final_review":str(report.get("final_review",""))[:1200]}
    if repair_mode:
        last_cycle["repair_required"]=True
        last_cycle["failed_task"]=str(last_step.get("task",""))[:600]
        last_cycle["failed_check_log"]=str(last_step.get("check_log",""))[-12000:]
        last_cycle["repair_branch"]=repair_ref
    summary=json.dumps({"completed_tasks":tasks,"last_cycle":last_cycle},ensure_ascii=False,separators=(",",":"))
    if len(summary)>30000:summary=json.dumps({"completed_tasks":tasks[-20:],"last_cycle":last_cycle},ensure_ascii=False,separators=(",",":"))
    if len(summary)>60000:return None
    targets=report.get("targets",[])
    if not isinstance(targets,list) or not targets:return None
    goal=str(report.get("goal",""))
    if repair_mode:
        goal += (
            "\n\nMANDATORY REPAIR CYCLE: Resume from the existing unmerged branch "
            + str(repair_ref)
            + ". The previous cycle was blocked by failed automated checks. First inspect "
            "the failed check log in prior_cycle_summary, repair the root cause with minimal "
            "source-correct changes, and rerun the full configured checks. Do not start an "
            "unrelated feature until the inherited failure is fixed. Never open or merge a PR "
            "while any required check fails."
        )
    next_ref=repair_ref if repair_mode else (base if patch_nonempty and cycle_merged else current)
    return {"project_goal":goal,"target_repository":repo,"target_ref":next_ref,"target_base_ref":base,"project_profile":profile,"base_url":str(report.get("base_url","https://integrate.api.nvidia.com/v1")),"model":str(report.get("model","auto")),"reviewer_model":str(report.get("reviewer_model_request","auto")),"targets":",".join(str(p) for p in targets),"check_profile":str(report.get("check_profile","n64-full")),"max_steps":str(report.get("max_steps",10)),"max_fix_rounds":str(report.get("max_fix_rounds",5)),"cycle_index":str(cycle+1),"max_cycles":str(maximum),"prior_cycle_summary":summary}

def wait_for_cycle_merge(token:str,run_id:int,attempt:int,timeout_seconds:int=5*60*60)->bool:
    """Wait for a published cycle PR, tolerating delayed creation and transient API failures."""
    branch=f"studio-ai/cycle-{run_id}-{attempt}"
    query=urllib.parse.urlencode({"state":"all","head":f"knkimon-lang:{branch}","base":"n64-local-netplay","per_page":30})
    deadline=time.monotonic()+timeout_seconds
    first_pr_deadline=time.monotonic()+15*60
    saw_pr=False
    while time.monotonic()<deadline:
        status,pulls=api_request(token,"GET",f"/repos/{EXPECTED_TARGET}/pulls?{query}")
        if status==200 and isinstance(pulls,list):
            for pr in pulls:
                if pr.get("head",{}).get("ref")!=branch:
                    continue
                saw_pr=True
                if pr.get("merged_at"):
                    print(f"Verified cycle PR #{pr.get('number')} merged.")
                    return True
                if pr.get("state")=="closed":
                    print(f"Cycle PR #{pr.get('number')} was closed without merge; continuation is blocked.")
                    return False
        if not saw_pr and time.monotonic()>=first_pr_deadline:
            print("No PR appeared within the 15-minute publication recovery window; preserving the branch and stopping safely.")
            return False
        time.sleep(30)
    print("Cycle PR merge wait reached its five-hour budget; the branch and PR remain available for recovery.")
    return False
def main()->int:
    report=json.loads(Path(os.environ["PREVIOUS_REPORT"]).read_text(encoding="utf-8"))
    if not isinstance(report,dict):
        raise ValueError("Previous cycle report must be a JSON object.")
    run_id=int(os.environ["PREVIOUS_RUN_ID"]);attempt=int(os.environ.get("PREVIOUS_RUN_ATTEMPT","1"))
    if run_id<=0 or attempt<=0:
        raise ValueError("Previous workflow run identifiers must be positive.")
    token=os.environ["GITHUB_TOKEN"];repository=os.environ["GITHUB_REPOSITORY"]
    if repository!="knkimon-lang/Studio_ai":
        raise ValueError("Continuation controller is locked to knkimon-lang/Studio_ai.")
    patch=Path(os.environ["PREVIOUS_PATCH"]);nonempty=patch.is_file() and patch.stat().st_size>0
    merged=False
    decision=report.get("decision")
    failed_checks=any(
        isinstance(item, dict) and item.get("checks_passed") is False
        and item.get("failure_kind", "automated_checks") != "semantic_progress"
        for item in report.get("steps", [])
    )
    if decision=="complete":
        print("Project completion was verified; no further cycle is required.")
        return 0
    if decision=="blocked" and not failed_checks:
        print("Continuation stopped: the reviewer/planner reported a non-test blocker.")
        return 0
    repair_mode=(decision=="blocked" and failed_checks) or (decision=="error" and nonempty)
    repair_ref=f"studio-ai/cycle-{run_id}-{attempt}" if repair_mode else None
    if repair_mode:
        branch_status,_=api_request(token,"GET",f"/repos/{EXPECTED_TARGET}/branches/{urllib.parse.quote(repair_ref or '',safe='')}")
        if branch_status!=200:
            print("Repair continuation stopped: the isolated checkpoint branch was not published.")
            return 0
    if nonempty and not repair_mode:
        if decision!="limit_reached":
            print("Continuation stopped: no verified cycle boundary requires another run.")
            return 0
        merged=wait_for_cycle_merge(token,run_id,attempt)
        if not merged:
            print("Continuation stopped: the verified cycle PR did not merge within the wait window.");return 0
    inputs=build_next_inputs(report,nonempty,merged,repair_ref)
    if inputs is None:
        print("Continuation stopped: completion, blocker, no progress, invalid state, or cycle budget reached.");return 0
    status,_=api_request(token,"POST",f"/repos/{repository}/actions/workflows/{WORKFLOW}/dispatches",{"ref":"main","inputs":inputs})
    if status not in {200,201,204}:raise RuntimeError(f"Unexpected workflow_dispatch status: {status}")
    print(f"Dispatched cycle {inputs['cycle_index']}/{inputs['max_cycles']} from {inputs['target_ref']} after merge={merged}.");return 0
if __name__=="__main__":
    try:raise SystemExit(main())
    except (KeyError,ValueError,RuntimeError,OSError,json.JSONDecodeError) as exc:
        print(f"Continuation dispatcher stopped safely: {exc}",file=sys.stderr);raise SystemExit(1)
