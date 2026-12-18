"""Skill packs: whole repositories of skills, installed with the ``skills`` CLI.

A pack is one GitHub repo and branch. Sync installs it into each client that is
missing any of its skills; ``agent-update`` compares the installed skills with
the branch and refreshes them. Skills are copied, not linked: Antigravity skips
a skill that is a link inside its own (linked) skills folder.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from agent_profile import deep_merge, select_clients

from . import common
from .catalog import load_catalogs
from .common import CONFIG, die, load_toml, report, warn


__all__ = ['Drift', 'Pack', 'PackUpdate', 'installed_skills', 'load_pack_targets', 'pack_drift', 'sync_skillpacks']

SKILL_FILE = 'SKILL.md'


@dataclass(frozen=True)
class Pack:
    """One skill repository at a branch, and the argv that runs ``npx`` here."""

    name: str
    repo: str
    ref: str
    npx: tuple[str, ...] = ('npx',)

    @classmethod
    def from_item(cls, item: Mapping) -> Pack:
        return cls(name=item['name'], repo=item['repo'], ref=item['ref'], npx=tuple(item['npx']))


@dataclass(frozen=True)
class Drift:
    """How the installed skills differ from the pack's branch, by skill name."""

    new: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    gone: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return bool(self.new or self.changed or self.gone)

    def __str__(self) -> str:
        counts = {'new': self.new, 'changed': self.changed, 'removed upstream': self.gone}
        return ', '.join(f'{len(names)} {label}' for label, names in counts.items() if names)


@dataclass(frozen=True)
class PackUpdate:
    """An installed pack that differs from its branch, and the agents it goes to."""

    pack: Pack
    agents: tuple[str, ...]
    drift: Drift

    def apply(self) -> list[str]:
        """Reinstall the pack, then remove the skills its branch no longer has; the failures."""
        failures = _install(self.pack, self.agents)
        if failures or not self.drift.gone:
            return failures
        done = _run([*self.pack.npx, '-y', 'skills', 'remove', *self.drift.gone, '--global', '--yes'])
        return [_failure(f'{self.pack.name}: skills remove', done)] if done.returncode != 0 else []


def _run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    # which() resolves Windows shims (npx.cmd); on POSIX it is the PATH lookup.
    exe = shutil.which(argv[0]) or argv[0]
    try:
        return subprocess.run(
            [exe, *argv[1:]], capture_output=True, text=True, encoding='utf-8', errors='replace', check=False
        )
    except OSError as exc:
        return subprocess.CompletedProcess(argv, 127, '', str(exc))


def _failure(action: str, done: subprocess.CompletedProcess[str]) -> str:
    lines = (done.stderr or done.stdout).strip().splitlines()
    return f'{action} failed: {lines[-1] if lines else f"exit {done.returncode}"}'


# --------------------------------------------------------------------------- #
# what is installed (the skills CLI's lock) and what the branch holds
# --------------------------------------------------------------------------- #
def _lock_path() -> Path:
    """The ``skills`` CLI's global lock, where the CLI itself looks for it."""
    state = os.environ.get('XDG_STATE_HOME')
    return Path(state) / 'skills' / '.skill-lock.json' if state else Path.home() / '.agents' / '.skill-lock.json'


def installed_skills(pack: Pack) -> dict[str, str]:
    """Skill name -> git tree hash, for the lock entries that came from this pack."""
    path = _lock_path()
    if not path.is_file():
        return {}
    try:
        skills = json.loads(path.read_text(encoding='utf-8')).get('skills', {})
    except (OSError, ValueError) as exc:
        die(f'{path}: cannot read: {exc}')
    return {
        name: entry.get('skillFolderHash', '')
        for name, entry in skills.items()
        if entry.get('source') == pack.repo and entry.get('ref') == pack.ref
    }


def _parse_tree(listing: str) -> dict[str, str]:
    """Skill name -> tree hash from ``git ls-tree -r -t``: folders holding a SKILL.md.

    A SKILL.md inside another skill's folder is that skill's material, not a skill.
    """
    entries = [line.split('\t', 1) for line in listing.splitlines() if '\t' in line]
    trees = {path: meta.split()[2] for meta, path in entries if meta.split()[1] == 'tree'}
    folders = {PurePosixPath(path).parent for _, path in entries if PurePosixPath(path).name == SKILL_FILE}
    top = [folder for folder in folders if folders.isdisjoint(folder.parents)]
    return {folder.name: trees[str(folder)] for folder in top if str(folder) in trees}


def _published(url: str, ref: str) -> dict[str, str] | None:
    """Skill name -> tree hash on the branch, or None when it cannot be read."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        clone = ['git', 'clone', '--quiet', '--depth', '1', '--filter=blob:none', '--no-checkout', '--branch', ref]
        if _run([*clone, url, tmp]).returncode != 0:
            return None
        listed = _run(['git', '-C', tmp, 'ls-tree', '-r', '-t', 'HEAD'])
        return _parse_tree(listed.stdout) if listed.returncode == 0 else None


def pack_drift(pack: Pack, url: str | None = None) -> Drift | None:
    """Installed skills against the branch; None when the branch cannot be read.

    An empty branch counts as unreadable, so a bad publish never removes skills.
    """
    published = _published(url or f'https://github.com/{pack.repo}.git', pack.ref)
    if not published:
        return None
    installed = installed_skills(pack)
    return Drift(
        new=tuple(sorted(published.keys() - installed.keys())),
        changed=tuple(sorted(n for n, tree in installed.items() if n in published and published[n] != tree)),
        gone=tuple(sorted(installed.keys() - published.keys())),
    )


# --------------------------------------------------------------------------- #
# install and sync
# --------------------------------------------------------------------------- #
def _install(pack: Pack, agents: Sequence[str]) -> list[str]:
    """Copy every skill of the pack into each agent's folder; the failures, if any."""
    source = f'{pack.repo}#{pack.ref}'
    flags = ['--global', '--skill', '*', '--yes', '--copy', '--no-telemetry']
    done = _run([*pack.npx, '-y', 'skills', 'add', source, '--agent', *agents, *flags])
    return [_failure(f'{pack.name}: skills add', done)] if done.returncode != 0 else []


def load_pack_targets(local: dict, ctx: dict) -> list[tuple[str, Path, Pack, tuple[str, ...]]]:
    """``(name, catalog file, pack, agents)`` per pack this machine's profile sends to a client."""
    profile = local.get('profile', {})
    clients = deep_merge(load_toml(common.CATALOG / 'clients.toml'), local.get('clients', {}))
    blocks = {c: clients[c]['skillpacks'] for c in select_clients(clients, profile) if 'skillpacks' in clients[c]}
    items = load_catalogs(ctx, local, profile)['skillpacks']
    targets = [
        (name, item['path'], Pack.from_item(item), tuple(b['agent'] for c, b in blocks.items() if c in item['clients']))
        for name, item in items.items()
    ]
    return [target for target in targets if target[3]]


def sync_skillpacks(client: str, cli: Mapping, packs: Mapping[str, Mapping]) -> bool:
    """Install each pack the client lacks, or has only some of. Updates are agent-update's job."""
    base = Path(cli['path']).expanduser()
    wanted = {name: Pack.from_item(item) for name, item in packs.items() if client in item['clients']}
    installed = {name: installed_skills(pack) for name, pack in wanted.items()}
    present = {name: [s for s in skills if (base / s / SKILL_FILE).is_file()] for name, skills in installed.items()}
    added = sorted(name for name in wanted if not present[name])
    changed = sorted(name for name in wanted if present[name] and len(present[name]) < len(installed[name]))
    dirty = report(client, base, added, changed, [], kind='skillpacks')
    if CONFIG.dry_run:
        return dirty
    for name in added + changed:
        for failure in _install(wanted[name], [cli['agent']]):
            warn(failure)
    return dirty
