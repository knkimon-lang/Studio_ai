"""Pure validation helpers for reviewer/planner cycle contracts."""
from __future__ import annotations

import re
from difflib import SequenceMatcher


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


def valid_review_completion(review: dict, pass_score: int = 95,
                            completion_signal: str = "STUDIO_AI_COMPLETE") -> bool:
    try:
        score = int(review.get("score", 0))
    except (TypeError, ValueError):
        score = 0
    checks = review.get("acceptance_checks", [])
    return (
        review.get("decision") == "complete"
        and review.get("goal_met") is True
        and score >= pass_score
        and str(review.get("completion_signal", "")).strip() == completion_signal
        and isinstance(review.get("evidence"), list) and bool(review["evidence"])
        and isinstance(review.get("unmet_requirements"), list) and not review["unmet_requirements"]
        and isinstance(checks, list) and bool(checks)
        and all(isinstance(item, dict) and item.get("passed") is True for item in checks)
    )


def usable_review(review: object, pass_score: int = 95,
                  completion_signal: str = "STUDIO_AI_COMPLETE") -> bool:
    if not isinstance(review, dict):
        return False
    decision = review.get("decision")
    if decision == "blocked":
        return bool(str(review.get("review", "")).strip())
    if decision == "continue":
        return bool(str(review.get("next_instruction", "")).strip())
    if decision == "complete":
        return valid_review_completion(review, pass_score, completion_signal)
    return False
