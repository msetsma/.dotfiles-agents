"""Scratch catalog, client folders and local Git pack."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest
import skill_sync


__all__ = ['CLIENTS', 'World', 'add_skill', 'git', 'snapshot']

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

    def set_local(self, profile: str = '') -> None:
        (self.catalog / 'local.toml').write_text(profile, encoding='utf-8')

    def places(self) -> skill_sync.Places:
        return skill_sync.Places(self.catalog, self.state / 'new', self.lock, lambda _pack: self.origin.as_uri())

    def run_new(self, *, update: bool = True, dry_run: bool = False) -> bool:
        return skill_sync.run(self.places(), dry_run=dry_run, update=update, within=self.root)
