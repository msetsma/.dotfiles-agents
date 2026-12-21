"""Skill packs: one shallow clone per pack, kept as plain skill folders in a cache.

``mise`` cannot hold this on Windows (its store path for a skill of the live pack
passes the 260 character limit), so git does the fetching, as it did for the old
engine's update check. Nothing here needs Node or the ``skills`` CLI.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from . import tree
from .catalog import SKILL_FILE, Pack
from .errors import PackError


__all__ = ['Locate', 'fetch_pack', 'github_url', 'legacy_names', 'pack_skills']

type Locate = Callable[[Pack], str]


def github_url(pack: Pack) -> str:
    return f'https://github.com/{pack.repo}.git'


def _skill_folders(root: Path) -> list[Path]:
    """Folders under ``root`` holding a SKILL.md, leaving out those inside another skill."""
    found: list[Path] = []
    for folder, subfolders, files in os.walk(root):
        subfolders[:] = [] if SKILL_FILE in files else sorted(s for s in subfolders if s != '.git')
        if SKILL_FILE in files:
            found.append(Path(folder))
    return found


def pack_skills(cache: Path) -> dict[str, Path]:
    """Skill name -> its folder, for a pack already in the cache; empty when it is not."""
    return {folder.name: folder for folder in sorted(cache.iterdir()) if folder.is_dir()} if cache.is_dir() else {}


def fetch_pack(pack: Pack, cache: Path, locate: Locate = github_url) -> dict[str, Path]:
    """Clone the pack's branch and replace the cache with its skills.

    A branch that cannot be cloned, or holds no skill, raises and leaves the cache
    as it was, so a bad publish never removes skills.
    """
    git = shutil.which('git')
    if git is None:
        raise PackError(f'{pack.name}: git not found')
    # autocrlf off: the copies must hold the bytes of the branch on every machine.
    clone = [git, '-c', 'core.autocrlf=false', 'clone', '--quiet', '--depth', '1', '--branch', pack.ref]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        done = subprocess.run([*clone, locate(pack), tmp], capture_output=True, text=True, check=False)
        if done.returncode != 0:
            raise PackError(f'{pack.name}: cannot clone {pack.repo}#{pack.ref}: {done.stderr.strip()[-200:]}')
        folders = _skill_folders(Path(tmp))
        if not folders:
            raise PackError(f'{pack.name}: {pack.repo}#{pack.ref} holds no skill')
        fresh = cache.with_name(cache.name + '.new')
        tree.remove(fresh)
        for folder in folders:
            shutil.copytree(folder, fresh / folder.name)
    tree.remove(cache)
    fresh.rename(cache)
    return pack_skills(cache)


def legacy_names(pack: Pack, lock: Path) -> frozenset[str]:
    """Skills the ``skills`` CLI recorded for this pack: what the old engine installed."""
    if not lock.is_file():
        return frozenset()
    try:
        skills = json.loads(lock.read_text(encoding='utf-8')).get('skills', {})
    except (OSError, ValueError) as exc:
        raise PackError(f'{lock}: cannot read: {exc}') from exc
    return frozenset(n for n, e in skills.items() if e.get('source') == pack.repo and e.get('ref') == pack.ref)
