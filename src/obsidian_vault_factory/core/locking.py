"""Cross-platform stdlib file locking isolated per vault root."""

from __future__ import annotations

import contextlib
import hashlib
import os
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import TextIO

if sys.platform == "win32":
    import msvcrt

    def _acquire(fh: TextIO) -> None:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)

    def _release(fh: TextIO) -> None:
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _acquire(fh: TextIO) -> None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)

    def _release(fh: TextIO) -> None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _lock_dir() -> Path:
    """Return a user-scoped lock directory avoiding predictable shared /tmp paths."""
    xdg = os.environ.get("XDG_RUNTIME_DIR", "").strip()
    if xdg:
        xdg_path = Path(xdg)
        if xdg_path.is_dir():
            return xdg_path / "obsidian-vault-factory"
    getuid = getattr(os, "getuid", None)
    if callable(getuid):
        return Path(tempfile.gettempdir()) / f"ovf-locks-{getuid()}"
    return Path(tempfile.gettempdir()) / "obsidian-vault-factory"


def vault_lock_path(vault_root: Path, lock_key: str) -> Path:
    """Return a deterministic temp lock file path scoped to the resolved vault root."""
    vault_hash = hashlib.sha256(str(vault_root.resolve()).encode("utf-8")).hexdigest()[:12]
    safe_key = "".join(ch if ch.isalnum() or ch in ("-", "_") else "-" for ch in lock_key)
    return _lock_dir() / f"ovf-{safe_key}-{vault_hash}.lock"


def note_lock_key(vault_root: Path, target: Path) -> str:
    """Return a consistent lock key for a target file within a vault."""
    resolved_root = vault_root.resolve()
    resolved_target = target.resolve()
    try:
        ident = resolved_target.relative_to(resolved_root).as_posix()
    except ValueError:
        ident = str(resolved_target)
    digest = hashlib.sha256(ident.encode("utf-8")).hexdigest()[:12]
    return f"note-{digest}"


def atomic_write_text(target: Path, content: str, encoding: str = "utf-8") -> None:
    """Atomically write UTF-8 text to target using a unique sibling temp file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding=encoding,
            dir=target.parent,
            prefix=f".{target.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = fh.name
            fh.write(content)
            fh.flush()
        os.replace(tmp_path, target)
        tmp_path = None
    finally:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                os.unlink(tmp_path)


@contextmanager
def vault_file_lock(vault_root: Path, lock_key: str) -> Iterator[Path]:
    """Acquire an exclusive lock scoped to a vault root and logical lock key."""
    lock_path = vault_lock_path(vault_root, lock_key)
    lock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with lock_path.open("a+", encoding="utf-8") as lock_fh:
        if sys.platform == "win32":
            lock_fh.seek(0, os.SEEK_END)
            if lock_fh.tell() == 0:
                lock_fh.write(" ")
                lock_fh.flush()
        _acquire(lock_fh)
        try:
            yield lock_path
        finally:
            _release(lock_fh)
