"""Strict parser for complete Studio_ai executor file blocks."""
from __future__ import annotations

import re

FENCE = chr(96) * 3
BLOCK = re.compile(
    r"^### FILE: ([^\r\n]+)\r?\n" + re.escape(FENCE)
    + r"[^\r\n]*\r?\n(.*?)^" + re.escape(FENCE) + r"[ \t]*$",
    re.MULTILINE | re.DOTALL,
)
HEADER = re.compile(r"(?m)^### FILE:[^\r\n]*$")


class ResponseFormatError(RuntimeError):
    """Executor output is missing complete file blocks."""


def parse_file_blocks(reply: str) -> list[tuple[str, str]]:
    if not isinstance(reply, str) or not reply.strip():
        raise ResponseFormatError("executor response is empty")
    blocks = BLOCK.findall(reply)
    headers = HEADER.findall(reply)
    if not blocks:
        if headers:
            raise ResponseFormatError("FILE header found but fenced content is incomplete")
        raise ResponseFormatError("executor returned no FILE blocks")
    if len(headers) != len(blocks):
        raise ResponseFormatError(
            f"incomplete FILE block detected ({len(blocks)} complete of {len(headers)} headers)"
        )
    normalized = [path.strip() for path, _ in blocks]
    if len(normalized) != len(set(normalized)):
        duplicates = sorted({path for path in normalized if normalized.count(path) > 1})
        raise ResponseFormatError(
            "duplicate FILE block path(s): " + ", ".join(duplicates)
        )
    return [(path.strip(), content) for path, content in blocks]
