"""Pure validation helpers for reviewer/planner cycle contracts."""
from __future__ import annotations

import re
from difflib import SequenceMatcher, unified_diff


def has_semantic_change(diff: str) -> bool:
    """Return False for empty or whitespace-only unified diffs."""
    removed: list[str] = []
    added: list[str] = []
    for line in diff.splitlines():
        if line.startswith(("--- ", "+++ ")):
            continue
        if line.startswith("-"):
            removed.extend(re.findall(r"\S+", line[1:]))
        elif line.startswith("+"):
            added.extend(re.findall(r"\S+", line[1:]))
    return removed != added


def has_semantic_file_delta(
    before: dict[str, str],
    after: dict[str, str],
    before_exists: dict[str, bool] | None = None,
    after_exists: dict[str, bool] | None = None,
) -> bool:
    """Require a semantic change caused by this step, not an earlier cumulative diff."""
    before_exists = before_exists or {}
    after_exists = after_exists or {}
    for path in sorted(set(before) | set(after) | set(before_exists) | set(after_exists)):
        old = before.get(path, "")
        new = after.get(path, "")
        if before_exists.get(path, old != "") != after_exists.get(path, new != ""):
            return True
        if old == new:
            continue
        diff = "".join(unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
        ))
        if has_semantic_change(diff):
            return True
    return False


def is_duplicate_task(candidate: str, previous_tasks: list[str]) -> bool:
    """Reject empty, exact, and near-identical repeated task instructions."""
    def normalize(value: str) -> str:
        return " ".join(re.findall(r"\w+", value.lower()))

    key = normalize(candidate)
    if not key:
        return True
    for previous in previous_tasks:
        old = normalize(previous)
        if key == old:
            return True
        if min(len(key), len(old)) >= 40 and SequenceMatcher(None, key, old).ratio() >= 0.94:
            return True
    return False


def valid_planner_plan(plan: object) -> bool:
    """Accept only a bounded, explicit planner decision."""
    if not isinstance(plan, dict):
        return False
    decision = plan.get("decision")
    if decision == "blocked":
        return isinstance(plan.get("review"), str) and bool(plan["review"].strip())
    if decision != "continue":
        return False
    task = plan.get("next_instruction")
    return isinstance(task, str) and 12 <= len(task.strip()) <= 1200


def valid_review_completion(review: dict, pass_score: int = 95,
                            completion_signal: str = "STUDIO_AI_COMPLETE") -> bool:
    score = review.get("score")
    checks = review.get("acceptance_checks")
    return (
        type(score) is int
        and score >= pass_score
        and review.get("decision") == "complete"
        and review.get("goal_met") is True
        and str(review.get("completion_signal", "")).strip() == completion_signal
        and isinstance(review.get("evidence"), list) and bool(review["evidence"])
        and all(isinstance(item, str) and item.strip() for item in review["evidence"])
        and isinstance(review.get("unmet_requirements"), list) and not review["unmet_requirements"]
        and isinstance(checks, list) and bool(checks)
        and all(
            isinstance(item, dict)
            and isinstance(item.get("name"), str) and bool(item["name"].strip())
            and item.get("passed") is True
            and isinstance(item.get("evidence"), str) and bool(item["evidence"].strip())
            for item in checks
        )
    )


def usable_review(review: object, pass_score: int = 95,
                  completion_signal: str = "STUDIO_AI_COMPLETE") -> bool:
    """Validate the full reviewer response shape before any decision is consumed."""
    if not isinstance(review, dict):
        return False
    score = review.get("score")
    if type(score) is not int or not 0 <= score <= 100:
        return False
    if not isinstance(review.get("goal_met"), bool):
        return False
    if not isinstance(review.get("review"), str) or not review["review"].strip():
        return False
    if not isinstance(review.get("evidence"), list):
        return False
    if not all(isinstance(item, str) and item.strip() for item in review["evidence"]):
        return False
    if not isinstance(review.get("unmet_requirements"), list):
        return False
    if not all(isinstance(item, str) and item.strip() for item in review["unmet_requirements"]):
        return False
    checks = review.get("acceptance_checks")
    if not isinstance(checks, list):
        return False
    if not all(
        isinstance(item, dict)
        and isinstance(item.get("name"), str) and bool(item["name"].strip())
        and isinstance(item.get("passed"), bool)
        and isinstance(item.get("evidence"), str) and bool(item["evidence"].strip())
        for item in checks
    ):
        return False
    decision = review.get("decision")
    if decision == "blocked":
        return True
    if decision == "continue":
        task = review.get("next_instruction")
        return (
            isinstance(task, str) and 12 <= len(task.strip()) <= 1200
            and not str(review.get("completion_signal", "")).strip()
        )
    if decision == "complete":
        return valid_review_completion(review, pass_score, completion_signal)
    return False
