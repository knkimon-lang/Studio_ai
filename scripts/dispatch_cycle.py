#!/usr/bin/env python3
"""Dispatch and optionally monitor the Studio_ai NVIDIA autonomous GitHub Actions cycle.

Requires Python 3.9+ and GH_TOKEN (or GITHUB_TOKEN) with Actions: write
permission on knkimon-lang/Studio_ai. No third-party dependencies.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

API = "https://api.github.com"
OWNER = "knkimon-lang"
REPO = "Studio_ai"
WORKFLOW = "agent-loop.yml"
DEFAULT_REF = "main"
DEFAULT_TARGET_REPO = "knkimon-lang/mupen64plus-libretro-nx"
DEFAULT_TARGET_REF = "n64-local-netplay"
ACTIVE_STATUSES = {"queued", "in_progress", "requested", "waiting", "pending"}
TERMINAL_SUCCESS = {"success"}
USER_AGENT = "Studio-ai-dispatch-cycle/1.0"


class GitHubAPIError(RuntimeError):
    pass


def api_request(token: str, method: str, path: str,
                payload: dict[str, Any] | None = None) -> tuple[int, Any]:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        API + path,
        data=body,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": USER_AGENT,
            **({"Content-Type": "application/json"} if body is not None else {}),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = response.read(2_000_000)
            if not raw:
                return response.status, None
            try:
                return response.status, json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise GitHubAPIError("GitHub returned an invalid JSON response") from exc
    except urllib.error.HTTPError as exc:
        detail = exc.read(4000).decode("utf-8", errors="replace")
        if exc.code in {401, 403}:
            hint = " تحقق من صلاحية Actions: write وقيود SSO/التطبيق."
        elif exc.code == 404:
            hint = " تحقق من اسم المستودع ووجود workflow في الفرع الافتراضي."
        elif exc.code == 422:
            hint = " تحقق من أسماء المدخلات وقيمها ووجود workflow_dispatch."
        else:
            hint = ""
        raise GitHubAPIError(f"GitHub API HTTP {exc.code}: {detail}{hint}") from exc
    except urllib.error.URLError as exc:
        raise GitHubAPIError(f"تعذر الاتصال بـ GitHub: {exc.reason}") from exc


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="إطلاق ومراقبة دورة NVIDIA Autonomous Cycle في Studio_ai."
    )
    parser.add_argument("--target-repository", default=DEFAULT_TARGET_REPO)
    parser.add_argument("--target-ref", default=DEFAULT_TARGET_REF)
    parser.add_argument("--project-profile", choices=("n64-netplay", "generic"),
                        default="n64-netplay")
    parser.add_argument("--check-profile",
                        choices=("n64-full", "n64-android-arm64", "python", "none"),
                        default="n64-full")
    parser.add_argument("--max-steps", type=int, default=10)
    parser.add_argument("--max-fix-rounds", type=int, default=3)
    parser.add_argument("--project-goal", help="تمرير هدف مخصص بدلاً من الهدف الافتراضي في Workflow.")
    parser.add_argument("--no-wait", action="store_true",
                        help="إرسال التشغيل وطباعة رابطه دون انتظار اكتماله.")
    parser.add_argument("--allow-concurrent", action="store_true",
                        help="السماح بالإطلاق عند وجود دورة نشطة على main.")
    parser.add_argument("--poll-seconds", type=int, default=15)
    parser.add_argument("--timeout-minutes", type=int, default=100)
    return parser.parse_args()


def validate(args: argparse.Namespace) -> None:
    if not 1 <= args.max_steps <= 20:
        raise ValueError("--max-steps يجب أن يكون بين 1 و20")
    if not 1 <= args.max_fix_rounds <= 5:
        raise ValueError("--max-fix-rounds يجب أن يكون بين 1 و5")
    if not 5 <= args.poll_seconds <= 120:
        raise ValueError("--poll-seconds يجب أن يكون بين 5 و120")
    if not 1 <= args.timeout_minutes <= 180:
        raise ValueError("--timeout-minutes يجب أن يكون بين 1 و180")
    if args.project_profile == "n64-netplay":
        if args.target_repository != DEFAULT_TARGET_REPO:
            raise ValueError("ملف n64-netplay لا يسمح بتغيير المستودع الهدف.")
        if args.target_ref in {"develop", "master"}:
            raise ValueError("الفرع develop وmaster محميان ولا يجوز استهدافهما.")


def workflow_runs(token: str) -> list[dict[str, Any]]:
    query = urllib.parse.urlencode({
        "branch": DEFAULT_REF, "event": "workflow_dispatch", "per_page": 50,
    })
    path = f"/repos/{OWNER}/{REPO}/actions/workflows/{WORKFLOW}/runs?{query}"
    _, data = api_request(token, "GET", path)
    if not isinstance(data, dict):
        raise GitHubAPIError("لم تُرجع GitHub قائمة تشغيل صالحة.")
    return data.get("workflow_runs", [])


def main() -> int:
    args = parse_args()
    validate(args)
    token = (os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or "").strip()
    if not token:
        raise ValueError("اضبط GH_TOKEN أو GITHUB_TOKEN محلياً؛ لا تضع الرمز داخل السكربت.")

    print(f"المستودع: {OWNER}/{REPO}")
    print(f"Workflow: {WORKFLOW} | ref: {DEFAULT_REF}")
    print(f"المشروع: {args.target_repository}@{args.target_ref}")
    print(f"الفحص: {args.check_profile} | الخطوات: {args.max_steps} | الإصلاح: {args.max_fix_rounds}")

    existing = workflow_runs(token)
    previous_run_ids = {run.get("id") for run in existing}
    active = [run for run in existing
              if run.get("head_branch") == DEFAULT_REF
              and run.get("status") in ACTIVE_STATUSES]
    if active and not args.allow_concurrent:
        latest = active[0]
        raise GitHubAPIError(
            f"توجد دورة نشطة بالفعل (run #{latest.get('id')}, "
            f"status={latest.get('status')}). استخدم --allow-concurrent بعد التحقق."
        )

    inputs: dict[str, str] = {
        "target_repository": args.target_repository,
        "target_ref": args.target_ref,
        "project_profile": args.project_profile,
        "check_profile": args.check_profile,
        "max_steps": str(args.max_steps),
        "max_fix_rounds": str(args.max_fix_rounds),
    }
    if args.project_goal:
        inputs["project_goal"] = args.project_goal

    started_at = datetime.now(timezone.utc)
    status, result = api_request(
        token, "POST",
        f"/repos/{OWNER}/{REPO}/actions/workflows/{WORKFLOW}/dispatches",
        {"ref": DEFAULT_REF, "inputs": inputs},
    )

    run_id = result.get("workflow_run_id") if isinstance(result, dict) else None
    run_url = result.get("html_url") if isinstance(result, dict) else None
    if not run_id:
        print("تم قبول طلب الإطلاق من GitHub؛ يجري تحديد رقم التشغيل...")
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            time.sleep(3)
            candidates = workflow_runs(token)
            matches = [
                run for run in candidates
                if run.get("head_branch") == DEFAULT_REF
                and run.get("event") == "workflow_dispatch"
                and run.get("id") not in previous_run_ids
                and run.get("created_at")
                and datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
                    >= started_at
            ]
            if matches:
                run_id = matches[0].get("id")
                run_url = matches[0].get("html_url")
                break
        if not run_id:
            raise GitHubAPIError(
                "أُرسل طلب التشغيل لكن تعذر ربطه برقم Run خلال 90 ثانية. "
                "افتح صفحة Actions للتحقق قبل إعادة الإطلاق."
            )

    if not run_url:
        run_url = f"https://github.com/{OWNER}/{REPO}/actions/runs/{run_id}"
    print(f"تم إطلاق الدورة بنجاح (HTTP {status}).")
    print(f"Run ID: {run_id}")
    print(f"الرابط: {run_url}")

    if args.no_wait:
        return 0

    deadline = time.monotonic() + args.timeout_minutes * 60
    run_path = f"/repos/{OWNER}/{REPO}/actions/runs/{run_id}"
    while time.monotonic() < deadline:
        _, run = api_request(token, "GET", run_path)
        state = run.get("status", "unknown")
        conclusion = run.get("conclusion")
        print(f"الحالة: {state}" + (f" | النتيجة: {conclusion}" if conclusion else ""))
        if state == "completed":
            if conclusion in TERMINAL_SUCCESS:
                print("اكتملت دورة GitHub Actions بنجاح. هذا لا يغني عن مراجعة تقرير NVIDIA والفرع الناتج.")
                return 0
            print(f"انتهى التشغيل دون نجاح: {conclusion}")
            return 1
        time.sleep(args.poll_seconds)

    print(f"انتهت مهلة المراقبة. التشغيل قد يستمر على GitHub: {run_url}")
    return 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, GitHubAPIError) as exc:
        print(f"خطأ: {exc}", file=sys.stderr)
        raise SystemExit(2)
