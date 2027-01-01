"""Merge, ownership, JSONC refusal and conflict tests for settings."""

from __future__ import annotations

import json
from pathlib import Path

import config_sync
import pytest
from agentkit.errors import CatalogError


ITEM = 'name = "quiet"\nclients = ["claude-code"]\n[values.attribution]\ncommit = ""\npr = ""\n'


def _setup(root: Path, seed: str) -> tuple[Path, Path]:
    cat = root / 'catalog'
    (cat / 'settings').mkdir(parents=True)
    target = root / 'home' / 'settings.json'
    target.parent.mkdir()
    target.write_text(seed, encoding='utf-8')
    (cat / 'settings' / 'quiet.toml').write_text(ITEM, encoding='utf-8')
    (cat / 'clients.toml').write_text(f'[claude-code.settings]\npath = "{target.as_posix()}"\n', encoding='utf-8')
    (cat / 'paths.toml').write_text('[vars]\nAGENT_HOME = "/repo"\n', encoding='utf-8')
    return cat, target


def _run(root: Path, cat: Path, *, dry_run: bool = False) -> bool:
    places = config_sync.Places(cat, root / 'state')
    return config_sync.run(places, dry_run=dry_run, kinds=('settings',), within=root)


def test_merges_and_removes_only_its_own_keys(tmp_path: Path) -> None:
    cat, target = _setup(tmp_path, '{"theme": "dark", "attribution": {"commit": "old"}}')
    before = target.read_text(encoding='utf-8')
    assert _run(tmp_path, cat, dry_run=True) is True
    assert target.read_text(encoding='utf-8') == before

    assert _run(tmp_path, cat) is True
    assert json.loads(target.read_text(encoding='utf-8')) == {'theme': 'dark', 'attribution': {'commit': '', 'pr': ''}}
    assert _run(tmp_path, cat) is False

    (cat / 'settings' / 'quiet.toml').unlink()
    assert _run(tmp_path, cat) is True
    assert json.loads(target.read_text(encoding='utf-8')) == {'theme': 'dark'}


def test_leaves_a_commented_file_alone(tmp_path: Path) -> None:
    seed = '{\n  // mine\n  "theme": "dark"\n}\n'
    cat, target = _setup(tmp_path, seed)
    assert _run(tmp_path, cat) is True
    assert target.read_text(encoding='utf-8') == seed


@pytest.mark.parametrize(
    'other',
    [
        'name = "other"\nclients = ["claude-code"]\n[values.attribution]\ncommit = "x"\n',
        'name = "other"\nclients = ["claude-code"]\n[values.hooks]\nStop = []\n',
    ],
)
def test_refuses_a_key_set_twice_or_written_by_another_kind(tmp_path: Path, other: str) -> None:
    cat, _ = _setup(tmp_path, '{}')
    (cat / 'settings' / 'other.toml').write_text(other, encoding='utf-8')
    with pytest.raises(CatalogError):
        _run(tmp_path, cat)
