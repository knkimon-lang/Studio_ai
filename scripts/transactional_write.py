"""Atomic, rollback-capable application of a validated multi-file response."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Iterable


def _stage(path: Path, data: bytes, mode: int) -> Path:
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.studio-ai-", dir=path.parent)
    staged = Path(name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(staged, mode)
        return staged
    except BaseException:
        staged.unlink(missing_ok=True)
        raise


def apply_atomically(root: Path, files: Iterable[tuple[str, str, str | None]]) -> list[str]:
    """Stage every replacement before commit; restore prior files if any replace fails."""
    root = root.resolve()
    prepared = list(files)
    staged: dict[str, Path] = {}
    committed: list[str] = []
    old_modes: dict[str, int] = {}
    try:
        for name, content, old in prepared:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            resolved = path.resolve(strict=False)
            if path.is_symlink() or root not in resolved.parents:
                raise ValueError(f"Refusing symlink or redirected write target: {name}")
            if any(parent.is_symlink() for parent in path.parents if parent != root):
                raise ValueError(f"Refusing symlinked parent directory: {name}")
            current = path.read_text(encoding="utf-8") if path.is_file() else None
            if current != old:
                raise RuntimeError(f"Concurrent modification detected before commit: {name}")
            mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
            old_modes[name] = mode
            staged[name] = _stage(path, content.encode("utf-8"), mode)

        for name, content, old in prepared:
            path = root / name
            os.replace(staged[name], path)
            committed.append(name)

        for directory in {(root / name).parent for name, _, _ in prepared}:
            try:
                fd = os.open(directory, os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
            except OSError:
                pass
        return [name for name, content, old in prepared if old != content]
    except BaseException as original:
        rollback_errors: list[str] = []
        for name in reversed(committed):
            path = root / name
            old = next(old for candidate, _, old in prepared if candidate == name)
            try:
                if old is None:
                    path.unlink(missing_ok=True)
                else:
                    restore = _stage(path, old.encode("utf-8"), old_modes[name])
                    os.replace(restore, path)
            except BaseException as rollback_error:
                rollback_errors.append(f"{name}: {type(rollback_error).__name__}: {rollback_error}")
        if rollback_errors:
            raise RuntimeError(
                f"Multi-file write failed ({type(original).__name__}: {original}); "
                f"rollback also failed: {'; '.join(rollback_errors)}"
            ) from original
        raise
    finally:
        for temporary in staged.values():
            temporary.unlink(missing_ok=True)
