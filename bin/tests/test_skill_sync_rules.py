"""skill-sync on rule sets: folders of Markdown linked into a client's rules folder.

Run with: uv run --with pytest --with tomlkit pytest bin/tests/test_skill_sync_rules.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from skillsync.errors import CatalogError

from skill_fixtures import World


def _world_with_rules(tmp_path: Path, *names: str) -> tuple[World, Path]:
    """A scratch machine whose Claude Code takes the rule sets ``names``, and its rules folder."""
    world = World.build(tmp_path)
    rules = world.home / '.claude' / 'rules'
    clients = world.catalog / 'clients.toml'
    block = f'\n[claude-code.rules]\npath = "{rules.as_posix()}"\n'
    clients.write_text(clients.read_text(encoding='utf-8') + block, encoding='utf-8')
    for name in names:
        folder = world.catalog / 'rules' / name
        folder.mkdir(parents=True)
        (folder / 'style.md').write_text(f'# {name}\n', encoding='utf-8')
        text = f'name = "{name}"\nclients = ["claude-code"]\n'
        (world.catalog / 'rules' / f'{name}.toml').write_text(text, encoding='utf-8')
    return world, rules


def test_a_rule_set_is_linked_and_leaves_with_its_catalog_entry(tmp_path: Path) -> None:
    world, rules = _world_with_rules(tmp_path, 'common', 'python')
    assert world.run_new()
    assert (rules / 'python').resolve() == (world.catalog / 'rules' / 'python').resolve()
    assert not world.run_new()
    shutil.rmtree(world.catalog / 'rules' / 'python')
    (world.catalog / 'rules' / 'python.toml').unlink()
    assert world.run_new()
    assert [entry.name for entry in rules.iterdir()] == ['common']


def test_a_retired_rule_set_is_unlinked(tmp_path: Path) -> None:
    world, rules = _world_with_rules(tmp_path, 'common', 'python')
    world.run_new()
    (world.catalog / 'retired.toml').write_text('rules = ["python"]\n', encoding='utf-8')
    assert world.run_new()
    assert [entry.name for entry in rules.iterdir()] == ['common']


def test_hand_made_rules_are_left_alone(tmp_path: Path) -> None:
    world, rules = _world_with_rules(tmp_path, 'common')
    (rules / 'common').mkdir(parents=True)
    (rules / 'common' / 'mine.md').write_text('mine', encoding='utf-8')
    (rules / 'loose.md').write_text('mine', encoding='utf-8')
    world.run_new()
    assert not (rules / 'common').is_symlink()
    assert (rules / 'common' / 'mine.md').is_file()
    assert (rules / 'loose.md').is_file()


def test_a_rule_set_without_markdown_stops_the_run(tmp_path: Path) -> None:
    world, _ = _world_with_rules(tmp_path, 'common')
    (world.catalog / 'rules' / 'common' / 'style.md').unlink()
    with pytest.raises(CatalogError, match='rules common'):
        world.run_new()
