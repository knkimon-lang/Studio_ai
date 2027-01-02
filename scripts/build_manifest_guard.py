"""Pre-apply structural validation for make-based build manifests."""
from __future__ import annotations

import difflib
import re
from pathlib import Path

SOURCE_RE = re.compile(r"\$\(([A-Za-z_][A-Za-z0-9_]*)\)/([A-Za-z0-9_./+-]+\.(?:cpp|cxx|cc|c|S|s|asm))")
DIRECTIVE_RE = re.compile(r"^\s*(ifeq|ifneq|ifdef|ifndef|else|endif)\b(.*)$")


class BuildManifestError(ValueError):
    """A proposed build-manifest replacement is structurally unsafe."""


def _source_entries(text: str) -> list[tuple[str, str]]:
    return SOURCE_RE.findall(text)


def _validate_conditionals(text: str, path: str) -> None:
    stack: list[bool] = []
    for number, line in enumerate(text.splitlines(), 1):
        match = DIRECTIVE_RE.match(line)
        if not match:
            continue
        directive, tail = match.group(1), match.group(2).strip()
        if directive in {"ifeq", "ifneq", "ifdef", "ifndef"}:
            if not tail:
                raise BuildManifestError(f"{path}:{number}: empty {directive} directive")
            stack.append(False)
        elif directive == "else":
            if not stack:
                raise BuildManifestError(f"{path}:{number}: else without matching conditional")
            if stack[-1]:
                raise BuildManifestError(f"{path}:{number}: duplicate else in one conditional")
            is_else_if = bool(re.match(r"^(?:ifeq|ifneq|ifdef|ifndef)\b", tail))
            if tail and not (tail.startswith("#") or is_else_if):
                raise BuildManifestError(f"{path}:{number}: invalid text after else: {tail[:80]}")
            if not is_else_if:
                stack[-1] = True
        else:
            if tail and not tail.startswith("#"):
                raise BuildManifestError(f"{path}:{number}: unexpected text after endif: {tail[:80]}")
            if not stack:
                raise BuildManifestError(f"{path}:{number}: endif without matching conditional")
            stack.pop()
    if stack:
        raise BuildManifestError(f"{path}: {len(stack)} unterminated make conditional(s)")


SOURCE_ROOTS = {
    "ROOT_DIR": ".",
    "CORE_DIR": "mupen64plus-core",
    "LIBRETRO_DIR": "libretro",
    "LIBRETRO_COMM_DIR": "libretro-common",
    "RSPDIR": "mupen64plus-rsp-hle",
    "RSPDIR_PARALLEL": "mupen64plus-rsp-paraLLEl",
    "CXD4DIR": "mupen64plus-rsp-cxd4",
    "VIDEODIR_GLIDEN64": "GLideN64",
    "VIDEODIR_ANGRYLION": "mupen64plus-video-angrylion",
    "VIDEODIR_PARALLEL": "mupen64plus-video-paraLLEl",
    "VIEWPORT_DIR": "viewport",
    "NETPLAY_DIR": "netplay",
    "AUDIO_LIBRETRO_DIR": "custom/mupen64plus-core/plugin/audio_libretro",
    "MINIZIP_DIR": "mupen64plus-core/subprojects/minizip",
    "LIBPNG_DIR": "custom/dependencies/libpng",
    "XXHASH_DIR": "xxHash",
    "ZLIB_DIR": "custom/dependencies/libzlib",
}


def _resolve_source(variable: str, relative: str, root: Path) -> Path | None:
    base = SOURCE_ROOTS.get(variable)
    return root / base / relative if base is not None else None

MANIFEST_TASK_RE = re.compile(
    r"(?i)\\b(?:makefile(?:\\.common)?|android\\.mk|build manifest|source list|"
    r"translation unit|build system|linker configuration|compiler flags)\\b"
)


def validate_task_scope(path: str, task: str) -> None:
    """Require an explicit task-level reason before an agent edits build logic."""
    if Path(path).name not in {"Makefile", "Makefile.common", "Android.mk"}:
        return
    if not isinstance(task, str) or not MANIFEST_TASK_RE.search(task):
        raise BuildManifestError(
            f"{path}: edit rejected because the assigned task does not explicitly authorize "
            "build-manifest or build-configuration work. Keep build manifests unchanged "
            "for baseline tests, unrelated source fixes, and formatting tasks."
        )


def validate_candidate(path: str, old: str | None, new: str, root: Path) -> None:
    """Reject malformed conditionals, source-list deletion, duplicate entries, and missing new translation units."""
    if Path(path).name not in {"Makefile", "Makefile.common", "Android.mk"}:
        return
    if "\\t" in new:
        raise BuildManifestError(
            f"{path}: literal backslash-t text detected; use real tabs or existing indentation"
        )
    if "\r" in new:
        raise BuildManifestError(f"{path}: CR characters are not accepted in generated build manifests")
    _validate_conditionals(new, path)

    old_text = old or ""
    old_was_malformed = False
    if old is not None:
        if "\\t" in old:
            old_was_malformed = True
        try:
            _validate_conditionals(old, path)
        except BuildManifestError:
            old_was_malformed = True
    old_sources = _source_entries(old_text)
    new_sources = _source_entries(new)
    old_counts: dict[tuple[str, str], int] = {}
    new_counts: dict[tuple[str, str], int] = {}
    for item in old_sources:
        old_counts[item] = old_counts.get(item, 0) + 1
    for item in new_sources:
        new_counts[item] = new_counts.get(item, 0) + 1
    removed = []
    for item, count in old_counts.items():
        if new_counts.get(item, 0) < count:
            variable, relative = item
            resolved = _resolve_source(variable, relative, root)
            # A stale manifest reference to a file that does not exist is safe to remove.
            if resolved is not None and not resolved.is_file():
                continue
            removed.extend([item] * (count - new_counts.get(item, 0)))
    if removed:
        sample = ", ".join(f"$({var})/{rel}" for var, rel in removed[:5])
        raise BuildManifestError(
            f"{path}: existing source-list entries were removed ({sample}). "
            "Preserve implementation units unless a separately proven source deletion is the task."
        )

    for item, count in new_counts.items():
        if count > old_counts.get(item, 0) and count > 1:
            raise BuildManifestError(f"{path}: duplicate source-list entry: $({item[0]})/{item[1]}")
        if count > old_counts.get(item, 0):
            variable, relative = item
            resolved = _resolve_source(variable, relative, root)
            if resolved is None:
                raise BuildManifestError(
                    f"{path}: cannot resolve source directory variable $({variable}) "
                    f"for newly added unit {relative}"
                )
            if not resolved.is_file():
                raise BuildManifestError(
                    f"{path}: newly added source does not exist: {resolved.relative_to(root)}"
                )

    if old is not None and old != new and not old_was_malformed:
        diff = list(difflib.unified_diff(old.splitlines(), new.splitlines(), lineterm=""))
        whitespace_only = 0
        for line in diff:
            if not line.startswith(("+", "-")) or line.startswith(("+++", "---")):
                continue
            if line[1:].strip() == "":
                whitespace_only += 1
        if whitespace_only > 12:
            raise BuildManifestError(
                f"{path}: excessive whitespace-only churn ({whitespace_only} changed blank/indent lines); "
                "submit a minimal build-manifest edit"
            )
