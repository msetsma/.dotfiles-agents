"""Find a usable bash: on Windows Git Bash, never WSL's or the Store stub."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


__all__ = ['find_bash']

# Windows bash.exe that is not Git Bash: the WSL launcher and the Store stub.
FOREIGN_BASH_DIRS = ('system32', 'windowsapps')


def is_foreign_bash(path: Path) -> bool:
    return any(part.lower() in FOREIGN_BASH_DIRS for part in path.parts)


def git_bash_near_git() -> str | None:
    """Git for Windows keeps bash.exe in <Git>/bin, beside <Git>/cmd/git.exe."""
    git = shutil.which('git')
    if not git:
        return None
    for parent in list(Path(git).parents)[:3]:
        cand = parent / 'bin' / 'bash.exe'
        if cand.is_file():
            return str(cand)
    return None


def windows_bash_on_path() -> str | None:
    for entry in os.environ.get('PATH', '').split(os.pathsep):
        cand = Path(entry) / 'bash.exe'
        if entry and cand.is_file() and not is_foreign_bash(cand):
            return str(cand)
    return None


def find_bash(windows: bool = os.name == 'nt') -> str | None:
    """bash for bin/agent-sync. On Windows: Git Bash, never WSL's or the Store stub."""
    if not windows:
        return shutil.which('bash')
    return git_bash_near_git() or windows_bash_on_path()
