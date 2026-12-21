"""skill-sync against the old engine: the same folders from the same inputs.

Each case starts both from one saved state (empty, or folders the old engine
filled, then drifted, partly removed, or given hand-made neighbours), runs the old
engine, restores the state, runs skill-sync, and compares the client folders:
names, link or copy, link targets and the bytes of every copied file. skill-sync
then runs again and must change nothing.

Run with: uv run --with pytest --with tomlkit pytest bin/tests/test_skill_sync_equivalence.py
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from skill_fixtures import CLIENTS, World, add_skill, snapshot


def _nothing(world: World) -> None:
    """The folders as the old engine left them, and a catalog that has not moved."""


def _drifted(world: World) -> None:
    """A managed link led elsewhere, and every copy of one pack skill stale."""
    link = world.folder('claude-code') / 'a'
    link.unlink()
    link.symlink_to(world.catalog / 'skills' / 'b', target_is_directory=True)
    add_skill(world.origin / 'skills' / 'pk-edit', 'v2')
    world.publish()


def _missing_copy(world: World) -> None:
    """One client lost a copy; the pack's branch has not moved."""
    shutil.rmtree(world.folder('codex') / 'pk-keep')


def _partly_removed(world: World) -> None:
    """One skill gone from the catalog, one retired, one dropped from the pack and one added."""
    world.drop_catalog_skill('b')
    (world.catalog / 'retired.toml').write_text('skills = ["c"]\n', encoding='utf-8')
    shutil.rmtree(world.origin / 'skills' / 'pk-old')
    add_skill(world.origin / 'skills' / 'pk-fresh')
    world.publish()


def _neighbours(world: World) -> None:
    """Hand-made things beside the managed ones, then the removals of ``_partly_removed``."""
    outside = world.root / 'elsewhere' / 'mine'
    add_skill(outside)
    for client in CLIENTS:
        folder = world.folder(client)
        add_skill(folder / 'handmade')
        (folder / 'foreign').symlink_to(outside, target_is_directory=True)
        (folder / 'notes.txt').write_text('keep me', encoding='utf-8')
        (folder / 'learned' / 'deep').mkdir(parents=True)
    _partly_removed(world)


def _narrowed_profile(world: World) -> None:
    """The profile now leaves out a tag, a name and a client."""
    world.set_local(
        '[profile]\nclients = ["claude-code", "antigravity"]\nexclude_tags = ["personal"]\nexclude = ["b"]\n'
    )


CASES: dict[str, Callable[[World], None]] = {
    'populated': _nothing,
    'drifted': _drifted,
    'missing-copy': _missing_copy,
    'partly-removed': _partly_removed,
    'hand-made-neighbours': _neighbours,
    'narrowed-profile': _narrowed_profile,
}


def _compare(world: World, monkeypatch: pytest.MonkeyPatch) -> dict:
    """Run both from the current state; the folders they agree on."""
    profile = (world.catalog / 'local.toml').read_text(encoding='utf-8').partition('[kinds]')[0]
    kept = world.save()
    world.run_old(monkeypatch)
    old = snapshot(world.home)
    world.restore(kept)
    world.set_local(profile, engine=False)
    world.run_new()
    new = snapshot(world.home)
    assert new == old
    assert not world.run_new(), 'a second apply must change nothing'
    assert snapshot(world.home) == old
    return old


def test_empty_target_gets_the_same_links_and_copies(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World.build(tmp_path)
    found = _compare(world, monkeypatch)
    assert found['.claude/skills/a'] == ('link', str((world.catalog / 'skills' / 'a').resolve()))
    assert found['.gemini/config/skills/pk-keep'] == ('folder', None)
    assert found['.gemini/config/skills/pk-keep/notes.md'] == ('file', b'more\n')
    assert '.agents/skills/a' not in found, 'codex has no skills block, so it gets pack copies only'


@pytest.mark.parametrize('case', CASES)
def test_same_result_from_a_target_the_old_engine_filled(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World.build(tmp_path)
    world.run_old(monkeypatch)
    CASES[case](world)
    start = snapshot(world.home)
    after = _compare(world, monkeypatch)
    assert (after != start) == (case != 'populated'), 'the case must move something, or nothing was compared'


def test_neighbours_survive_both(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World.build(tmp_path)
    world.run_old(monkeypatch)
    _neighbours(world)
    found = _compare(world, monkeypatch)
    for folder, _ in CLIENTS.values():
        assert found[f'{folder}/handmade/SKILL.md'][0] == 'file'
        assert found[f'{folder}/foreign'] == ('link', str((world.root / 'elsewhere' / 'mine').resolve()))
        assert found[f'{folder}/notes.txt'] == ('file', b'keep me')
        assert f'{folder}/pk-old' not in found
    assert '.claude/skills/b' not in found


def test_old_engine_leaves_stale_copies_when_another_client_lost_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The one place they differ, and the old engine is the one that is wrong.

    The ``skills`` CLI keeps one lock for every client. Filling the gap in one
    client reinstalls the pack there and moves the lock to the new commit, so the
    update check no longer sees that the other clients hold the old one.
    """
    world = World.build(tmp_path)
    world.run_old(monkeypatch)
    _missing_copy(world)
    add_skill(world.origin / 'skills' / 'pk-edit', 'v2')
    world.publish()
    kept = world.save()
    world.run_old(monkeypatch)
    old = snapshot(world.home)
    world.restore(kept)
    world.set_local(engine=False)
    world.run_new()
    new = snapshot(world.home)
    stale = {key for key in new if new[key] != old[key]}
    assert stale == {'.claude/skills/pk-edit/SKILL.md', '.gemini/config/skills/pk-edit/SKILL.md'}
    text = '---\nname: pk-edit\n---\n{}\n'
    assert all(old[key] == ('file', text.format('v1').encode()) for key in stale)
    assert all(new[key] == ('file', text.format('v2').encode()) for key in stale)
