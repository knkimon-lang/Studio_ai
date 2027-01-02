"""Strict JSON object parsing for model role contracts."""
from __future__ import annotations

import json
import re

FENCE = chr(96) * 3


class JSONContractError(ValueError):
    """Model output is not exactly one valid JSON object."""


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise JSONContractError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str):
    raise JSONContractError(f"non-standard JSON constant is forbidden: {value}")


def parse_object(reply: str) -> dict:
    if not isinstance(reply, str) or not reply.strip():
        raise JSONContractError("model response is empty")
    candidate = reply.strip()
    if candidate.startswith(FENCE):
        match = re.fullmatch(re.escape(FENCE) + r"(?:json)?[ \t]*\r?\n(.*?)\r?\n" + re.escape(FENCE), candidate, re.DOTALL)
        if not match:
            raise JSONContractError("fenced JSON must contain exactly one complete JSON block")
        candidate = match.group(1).strip()
    try:
        value = json.loads(
            candidate,
            object_pairs_hook=_unique_object,
            parse_constant=_reject_constant,
        )
    except JSONContractError:
        raise
    except (json.JSONDecodeError, TypeError) as exc:
        raise JSONContractError(f"response is not strict JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise JSONContractError("response must be exactly one JSON object")
    return value
