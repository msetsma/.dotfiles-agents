"""Folder work: links, copies, and telling whether what is there is what is wanted."""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path


__all__ = ['digest', 'is_link', 'points_into', 'remove', 'sweep', 'write_copy', 'write_link']

# A copy is built under this name and renamed, so a folder is never half a skill.
PARTIAL = '.skill-sync-partial'


def is_link(path: Path) -> bool:
    """True for a symlink and for a Windows junction (what ``mise skills sync`` makes there)."""
    return path.is_symlink() or os.path.isjunction(path)


def resolves_to(path: Path, target: Path) -> bool:
    return is_link(path) and os.path.realpath(path) == os.path.realpath(target)


def points_into(path: Path, root: Path) -> bool:
    """True for a link whose target is ``root`` or under it."""
    return is_link(path) and Path(os.path.realpath(path)).is_relative_to(os.path.realpath(root))


def digest(folder: Path) -> str:
    """A hash of every file under ``folder``: its relative path and its bytes."""
    found = hashlib.sha256()
    for path in sorted(p for p in folder.rglob('*') if p.is_file()):
        found.update(path.relative_to(folder).as_posix().encode() + b'\0' + path.read_bytes() + b'\0')
    return found.hexdigest()


def same_copy(path: Path, source: Path) -> bool:
    return path.is_dir() and not is_link(path) and digest(path) == digest(source)


def remove(path: Path) -> None:
    """Delete a link without following it, or a real folder with everything in it."""
    if os.path.isjunction(path):
        Path(path).rmdir()
    elif path.is_symlink():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def write_link(path: Path, source: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    remove(path)
    path.symlink_to(source, target_is_directory=True)


def write_copy(path: Path, source: Path) -> None:
    """Copy ``source`` to ``path`` by way of a sibling folder and one rename."""
    partial = path.with_name(f'{path.name}{PARTIAL}')
    path.parent.mkdir(parents=True, exist_ok=True)
    remove(partial)
    shutil.copytree(source, partial)
    remove(path)
    partial.rename(path)


def sweep(base: Path) -> None:
    """Remove what an interrupted ``write_copy`` left in ``base``."""
    for leftover in base.glob(f'*{PARTIAL}') if base.is_dir() else ():
        remove(leftover)
