"""A scratch catalog, client folders and pack repository, and the two engines run on them.

``World`` builds everything under one temporary folder. ``run_old`` runs the old
engine's skill and skill pack syncers plus the pack update ``agent-update`` does,
with the ``skills`` CLI replaced by ``FakeSkillsCli`` (it copies from the pack
repository and keeps the CLI's lock file, which is all the engine reads of it).
``run_new`` runs skill-sync. Both read the same catalog and the same folders.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import agent_sync
import pytest
import skill_sync
from agent_profile import deep_merge, select_clients
from agentsync import common, skillpacks
from agentsync.catalog import load_catalogs, load_retired
from agentsync.kinds import load_switch
from agentsync.skillpacks import PackUpdate, load_pack_targets, pack_drift


__all__ = ['CLIENTS', 'FakeSkillsCli', 'World', 'add_skill', 'git', 'snapshot']

GIT = shutil.which('git')
# client -> (its folder under home, the kinds it takes), as in catalog/clients.toml.
CLIENTS = {
    'claude-code': ('.claude/skills', ('skills', 'skillpacks')),
    'codex': ('.agents/skills', ('skillpacks',)),
    'antigravity': ('.gemini/config/skills', ('skillpacks',)),
}


def add_skill(folder: Path, text: str = 'v1') -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'SKILL.md').write_text(f'---\nname: {folder.name}\n---\n{text}\n', encoding='utf-8', newline='\n')


def git(repo: Path, *args: str) -> str:
    assert GIT is not None
    quiet = ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false']
    argv = [GIT, '-C', str(repo), *quiet, '-c', 'core.hooksPath=none', '-c', 'core.autocrlf=false', *args]
    return subprocess.run(argv, check=True, capture_output=True, text=True).stdout.strip()


def snapshot(root: Path) -> dict[str, tuple[str, object]]:
    """Every entry under ``root``: a link and where it leads, a file and its bytes, or a folder."""
    found: dict[str, tuple[str, object]] = {}
    for folder, subfolders, files in os.walk(root):
        for name in [*subfolders, *files]:
            path = Path(folder, name)
            key = path.relative_to(root).as_posix()
            if path.is_symlink() or os.path.isjunction(path):
                found[key] = ('link', os.path.realpath(path))
            else:
                found[key] = ('file', path.read_bytes()) if path.is_file() else ('folder', None)
        subfolders[:] = [s for s in subfolders if not Path(folder, s).is_symlink()]
    return found


@dataclass(frozen=True)
class FakeSkillsCli:
    """Stands in for ``npx skills``: ``add --copy`` and ``remove``, and the lock they keep."""

    origin: Path
    folders: dict[str, Path]
    lock: Path

    def _entries(self) -> dict[str, dict[str, str]]:
        return json.loads(self.lock.read_text(encoding='utf-8'))['skills'] if self.lock.is_file() else {}

    def _save(self, entries: dict[str, dict[str, str]]) -> None:
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        self.lock.write_text(json.dumps({'version': 3, 'skills': entries}), encoding='utf-8')

    def _add(self, argv: Sequence[str]) -> None:
        repo, _, ref = argv[argv.index('add') + 1].partition('#')
        agents = argv[argv.index('--agent') + 1 : argv.index('--global')]
        names = sorted(p.name for p in (self.origin / 'skills').iterdir())
        for agent in agents:
            for name in names:
                shutil.rmtree(self.folders[agent] / name, ignore_errors=True)
                shutil.copytree(self.origin / 'skills' / name, self.folders[agent] / name)
        hashes = {name: git(self.origin, 'rev-parse', f'HEAD:skills/{name}') for name in names}
        added = {name: {'source': repo, 'ref': ref, 'skillFolderHash': tree} for name, tree in hashes.items()}
        self._save({**self._entries(), **added})

    def _remove(self, argv: Sequence[str]) -> None:
        names = argv[argv.index('remove') + 1 : argv.index('--global')]
        for folder in self.folders.values():
            for name in names:
                shutil.rmtree(folder / name, ignore_errors=True)
        self._save({name: entry for name, entry in self._entries().items() if name not in names})

    def run(self, argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        if 'skills' not in argv:
            return subprocess.run(list(argv), capture_output=True, text=True, check=False)
        (self._add if 'add' in argv else self._remove)(argv)
        return subprocess.CompletedProcess(argv, 0, '', '')


@dataclass(frozen=True)
class World:
    """One scratch machine: ``catalog``, ``home`` (the client folders), ``state`` and a pack repository."""

    root: Path

    @property
    def catalog(self) -> Path:
        return self.root / 'catalog'

    @property
    def home(self) -> Path:
        return self.root / 'world' / 'home'

    @property
    def state(self) -> Path:
        return self.root / 'world' / 'state'

    @property
    def origin(self) -> Path:
        return self.root / 'origin'

    @property
    def lock(self) -> Path:
        return self.state / 'skills' / '.skill-lock.json'

    def folder(self, client: str) -> Path:
        return self.home / CLIENTS[client][0]

    @classmethod
    def build(cls, root: Path) -> World:
        """Catalog skills ``a``, ``b`` and ``c`` (tagged personal), and a pack of ``pk-keep``, ``pk-edit``, ``pk-old``."""
        if GIT is None:
            pytest.skip('git not found')
        world = cls(root)
        for name in ('a', 'b', 'c'):
            world.catalog_skill(name, tags=['personal'] if name == 'c' else [])
        blocks = [
            f'[{client}.{kind}]\npath = "{world.folder(client).as_posix()}"\nagent = "{client}"\n'
            for client, (_, kinds) in CLIENTS.items()
            for kind in kinds
        ]
        (world.catalog / 'clients.toml').write_text('\n'.join(blocks), encoding='utf-8')
        (world.catalog / 'paths.toml').write_text('[commands]\nnpx = "npx"\n', encoding='utf-8')
        (world.catalog / 'retired.toml').write_text('skills = []\n', encoding='utf-8')
        (world.catalog / 'skillpacks').mkdir()
        pack = 'name = "p"\nrepo = "me/pack"\nref = "dist"\nclients = ["claude-code", "codex", "antigravity"]\n'
        (world.catalog / 'skillpacks' / 'p.toml').write_text(pack, encoding='utf-8')
        world.origin.mkdir()
        git(world.origin, 'init', '-q', '-b', 'dist')
        for name in ('pk-keep', 'pk-edit', 'pk-old'):
            add_skill(world.origin / 'skills' / name)
        (world.origin / 'skills' / 'pk-keep' / 'notes.md').write_text('more\n', encoding='utf-8', newline='\n')
        world.publish()
        world.home.mkdir(parents=True)
        world.state.mkdir()
        world.set_local()
        if not world.links_work():
            pytest.skip('symlinks unsupported (Windows without Developer Mode)')
        return world

    def links_work(self) -> bool:
        probe = self.root / 'probe-link'
        try:
            probe.symlink_to(self.catalog, target_is_directory=True)
        except OSError:
            return False
        probe.unlink()
        return True

    def catalog_skill(self, name: str, tags: Sequence[str] = ()) -> None:
        add_skill(self.catalog / 'skills' / name)
        text = f'name = "{name}"\nclients = ["claude-code"]\ntags = {json.dumps(list(tags))}\n'
        (self.catalog / 'skills' / f'{name}.toml').write_text(text, encoding='utf-8')

    def drop_catalog_skill(self, name: str) -> None:
        shutil.rmtree(self.catalog / 'skills' / name)
        (self.catalog / 'skills' / f'{name}.toml').unlink()

    def publish(self) -> None:
        git(self.origin, 'add', '-A')
        git(self.origin, 'commit', '-qm', 'publish', '--allow-empty')

    def set_local(self, profile: str = '', *, engine: bool = True) -> None:
        """Write ``local.toml``: the profile, and who manages the two kinds."""
        on = 'true' if engine else 'false'
        text = f'{profile}\n[kinds]\nskills = {on}\nskillpacks = {on}\n'
        (self.catalog / 'local.toml').write_text(text, encoding='utf-8')

    def save(self) -> Path:
        """Keep a copy of the folders and state, to start a second run from the same place."""
        kept = self.root / 'kept'
        shutil.rmtree(kept, ignore_errors=True)
        shutil.copytree(self.root / 'world', kept, symlinks=True)
        return kept

    def restore(self, kept: Path) -> None:
        for client in CLIENTS:
            for entry in self.folder(client).iterdir() if self.folder(client).is_dir() else ():
                if entry.is_symlink():
                    entry.unlink()
        shutil.rmtree(self.root / 'world')
        shutil.copytree(kept, self.root / 'world', symlinks=True)

    def run_old(self, monkeypatch: pytest.MonkeyPatch, *, update: bool = True) -> None:
        """agent-sync for the two kinds, then the pack update of agent-update, then agent-sync again."""
        cli = FakeSkillsCli(self.origin, {client: self.folder(client) for client in CLIENTS}, self.lock)
        monkeypatch.setattr(common, 'CATALOG', self.catalog)
        monkeypatch.setattr(common.CONFIG, 'dry_run', False)
        monkeypatch.setenv('XDG_STATE_HOME', str(self.state))
        monkeypatch.setattr(skillpacks, '_run', cli.run)
        local = common.load_local()
        ctx = common.build_context(local)
        clients = deep_merge(common.load_toml(self.catalog / 'clients.toml'), local.get('clients', {}))
        selected = select_clients(clients, local.get('profile', {}))

        def sync() -> None:
            catalogs = load_catalogs(ctx, local, local.get('profile', {}))
            retired = load_retired(self.catalog / 'retired.toml', ctx)
            for client in selected:
                agent_sync.sync_client(client, clients[client], catalogs, retired, load_switch(local))

        sync()
        for _, _, pack, agents in (
            load_pack_targets(local, ctx) if update and load_switch(local).is_on('skillpacks') else []
        ):
            drift = pack_drift(pack, url=self.origin.as_uri())
            assert not drift or PackUpdate(pack, agents, drift).apply() == []
        sync()

    def places(self) -> skill_sync.Places:
        return skill_sync.Places(self.catalog, self.state / 'new', self.lock, lambda _pack: self.origin.as_uri())

    def run_new(self, *, update: bool = True, dry_run: bool = False) -> bool:
        return skill_sync.run(self.places(), dry_run=dry_run, update=update, within=self.root)
