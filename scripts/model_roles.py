"""Model-role selection helpers."""
from __future__ import annotations


class ModelRoleError(ValueError):
    """The reviewer model cannot be made distinct from the execution model."""


def select_distinct_reviewer_model(
    available: set[str],
    primary: str,
    requested: str = "auto",
    preferred: tuple[str, ...] = (),
) -> str:
    if requested.lower() != "auto":
        if requested not in available:
            raise ModelRoleError(f"requested reviewer model is unavailable: {requested}")
        if requested == primary:
            raise ModelRoleError("reviewer model must differ from the planner/executor model")
        return requested
    for candidate in preferred:
        if candidate in available and candidate != primary:
            return candidate
    raise ModelRoleError(
        "no distinct reviewer model is available; refusing same-model self-review"
    )
