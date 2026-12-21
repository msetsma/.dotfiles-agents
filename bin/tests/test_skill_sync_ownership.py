"""skill-sync on its own: the handover from the old engine, the switch, and the ownership record.

Run with: uv run --with pytest --with tomlkit pytest bin/tests/test_skill_sync_ownership.py
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest
import skill_sync
from skillsync import tree
from skillsync.errors import RecordError, SkillSyncError
from skillsync.ownership import Record, load_record, save_record

from skill_fixtures import CLIENTS, World, add_skill, snapshot


def _identities(world: World) -> dict[str, tuple[int, int]]:
    """Each entry of each client folder -> (inode, mtime): a recreated entry gets new ones."""
    entries = [entry for client in CLIENTS for entry in sorted(world.folder(client).iterdir())]
    return {str(entry): (os.lstat(entry).st_ino, os.lstat(entry).st_mtime_ns) for entry in entries}


def _handed_over(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    """Folders the old engine filled, with both kinds handed to skill-sync."""
    world = World.build(tmp_path)
    world.run_old(monkeypatch)
    world.set_local(engine=False)
    return world


# --------------------------------------------------------------------------- #
# handover and the switch
# --------------------------------------------------------------------------- #
def test_handover_adopts_what_the_old_engine_made_without_recreating_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _handed_over(tmp_path, monkeypatch)
    before, made = snapshot(world.home), _identities(world)
    assert not world.run_new(update=False)
    assert snapshot(world.home) == before
    assert _identities(world) == made
    record = load_record(world.places().record)
    assert record.names(world.folder('claude-code'), 'skills') == {'a', 'b', 'c'}
    assert record.names(world.folder('antigravity'), 'pack:p') == {'pk-keep', 'pk-edit', 'pk-old'}


def test_after_handover_a_skill_the_pack_drops_is_removed_everywhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _handed_over(tmp_path, monkeypatch)
    world.run_new(update=False)
    world.lock.unlink()  # the old CLI's lock is only read the first time
    shutil.rmtree(world.origin / 'skills' / 'pk-old')
    world.publish()
    assert world.run_new(update=True)
    assert not any((world.folder(client) / 'pk-old').exists() for client in CLIENTS)
    assert all((world.folder(client) / 'pk-keep' / 'SKILL.md').is_file() for client in CLIENTS)


def test_handover_takes_stale_copies_from_the_old_lock_but_not_hand_made_folders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = _handed_over(tmp_path, monkeypatch)
    add_skill(world.origin / 'skills' / 'pk-edit', 'v2')
    add_skill(world.origin / 'skills' / 'pk-mine', 'upstream')
    world.publish()
    add_skill(world.folder('codex') / 'pk-mine', 'written by hand')
    world.run_new(update=True)
    assert b'v2' in (world.folder('codex') / 'pk-edit' / 'SKILL.md').read_bytes()
    assert b'written by hand' in (world.folder('codex') / 'pk-mine' / 'SKILL.md').read_bytes()
    assert b'upstream' in (world.folder('antigravity') / 'pk-mine' / 'SKILL.md').read_bytes()


def test_the_two_do_not_fight_once_the_kinds_are_handed_over(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = _handed_over(tmp_path, monkeypatch)
    world.run_new(update=False)
    world.drop_catalog_skill('b')
    shutil.rmtree(world.origin / 'skills' / 'pk-old')
    world.publish()
    before = snapshot(world.home)
    world.run_old(monkeypatch)  # reads [kinds] and must leave both kinds alone, update included
    assert snapshot(world.home) == before
    world.run_new(update=True)
    after = snapshot(world.home)
    assert '.claude/skills/b' not in after
    assert '.agents/skills/pk-old' not in after
    for _ in range(2):
        world.run_old(monkeypatch)
        assert not world.run_new(update=True)
    assert snapshot(world.home) == after


def test_skill_sync_writes_nothing_while_the_old_engine_holds_a_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    world = World.build(tmp_path)
    world.run_old(monkeypatch)
    world.drop_catalog_skill('b')
    before = snapshot(world.root / 'world')
    caplog.set_level('INFO')
    assert not world.run_new(update=True)
    assert snapshot(world.root / 'world') == before
    assert 'skills: agent-sync still manages this kind (skipped)' in caplog.text
    assert world.run_new(dry_run=True), 'a dry run previews the kind'
    after = snapshot(world.root / 'world')
    assert {key for key in after if key not in before} == {key for key in after if key.startswith('state/new')}
    assert not world.places().record.exists(), 'a dry run may fill the pack cache, and writes nothing else'


def test_the_way_back_the_old_engine_accepts_what_skill_sync_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    world = World.build(tmp_path)
    world.set_local(engine=False)
    world.run_new()
    made = snapshot(world.home)
    world.set_local(engine=True)
    caplog.set_level('INFO')
    world.run_old(monkeypatch)
    assert snapshot(world.home) == made
    assert '[claude-code] skills' in caplog.text
    assert '+ a' not in caplog.text, "the links are the old engine's own kind of link, so it keeps them"
    assert '+ p' in caplog.text, 'it has no lock for the copies, so it installs the pack again over them'


# --------------------------------------------------------------------------- #
# the ownership record
# --------------------------------------------------------------------------- #
def test_an_interrupted_run_is_finished_by_the_next_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World.build(tmp_path)
    world.set_local(engine=False)
    real, calls = tree.write_copy, []

    def dies_on_the_second(path: Path, source: Path) -> None:
        calls.append(path)
        if len(calls) == 2:
            shutil.copytree(source, path.with_name(path.name + tree.PARTIAL))
            raise OSError('disk full')
        real(path, source)

    monkeypatch.setattr(tree, 'write_copy', dies_on_the_second)
    with pytest.raises(OSError, match='disk full'):
        world.run_new()
    record = load_record(world.places().record)
    assert {name for _, _, name in record.pending} == {'pk-keep', 'pk-edit', 'pk-old'}
    assert list(world.folder('claude-code').glob(f'*{tree.PARTIAL}'))

    monkeypatch.setattr(tree, 'write_copy', real)
    assert world.run_new()
    assert not load_record(world.places().record).pending
    assert not [p for client in CLIENTS for p in world.folder(client).glob(f'*{tree.PARTIAL}')]
    finished = snapshot(world.home)
    assert not world.run_new()
    wanted = {'a', 'b', 'c', 'pk-keep', 'pk-edit', 'pk-old'}
    assert {p.name for p in world.folder('claude-code').iterdir()} == wanted
    assert all((world.folder(client) / 'pk-keep' / 'notes.md').read_bytes() == b'more\n' for client in CLIENTS)
    assert snapshot(world.home) == finished


def test_a_skill_dropped_while_a_run_was_interrupted_is_still_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The copy was made but the run died before recording it; ``pending`` is what keeps it ours."""
    world = World.build(tmp_path)
    world.set_local(engine=False)
    monkeypatch.setattr(Record, 'finished', lambda *_: (_ for _ in ()).throw(OSError('killed')))
    with pytest.raises(OSError, match='killed'):
        world.run_new()
    monkeypatch.undo()
    assert (world.folder('codex') / 'pk-old').is_dir() or (world.folder('claude-code') / 'a').is_symlink()
    world.drop_catalog_skill('a')
    world.run_new()
    assert not (world.folder('claude-code') / 'a').exists()


def test_the_record_is_written_whole_and_a_broken_one_stops_the_run(tmp_path: Path) -> None:
    path = tmp_path / 'state' / 'skills-owned.json'
    record = Record().starting(tmp_path / 'f', 'skills', ['x']).finished(tmp_path / 'f', 'skills', ['x', 'y'])
    save_record(path, record)
    assert load_record(path) == record
    assert [p.name for p in path.parent.iterdir()] == ['skills-owned.json']
    assert record.names(tmp_path / 'f', 'skills') == {'x', 'y'}
    assert record.names(tmp_path / 'f', 'pack:p') == frozenset()
    path.write_text('{"version": 1, "owned"', encoding='utf-8')
    with pytest.raises(RecordError):
        load_record(path)


def test_a_name_taken_by_something_that_is_not_ours_is_left_alone(tmp_path: Path) -> None:
    world = World.build(tmp_path)
    world.set_local(engine=False)
    add_skill(world.folder('claude-code') / 'a', 'my own a')
    add_skill(world.folder('antigravity') / 'pk-keep', 'my own copy')
    world.run_new()
    assert b'my own a' in (world.folder('claude-code') / 'a' / 'SKILL.md').read_bytes()
    assert b'my own copy' in (world.folder('antigravity') / 'pk-keep' / 'SKILL.md').read_bytes()
    assert (world.folder('claude-code') / 'b').is_symlink()
    world.drop_catalog_skill('a')
    shutil.rmtree(world.origin / 'skills' / 'pk-keep')
    world.publish()
    world.run_new()
    assert (world.folder('claude-code') / 'a' / 'SKILL.md').is_file(), 'never recorded, so never removed'
    assert (world.folder('antigravity') / 'pk-keep' / 'SKILL.md').is_file()


def test_a_branch_that_cannot_be_read_or_is_empty_removes_nothing(tmp_path: Path) -> None:
    world = World.build(tmp_path)
    world.set_local(engine=False)
    world.run_new()
    before = snapshot(world.home)
    shutil.rmtree(world.origin / 'skills')
    world.publish()
    assert not world.run_new(update=True)
    assert snapshot(world.home) == before


def test_within_refuses_a_folder_outside_the_given_root(tmp_path: Path) -> None:
    world = World.build(tmp_path / 'in')
    with pytest.raises(SkillSyncError, match='outside'):
        skill_sync.run(world.places(), dry_run=True, within=tmp_path / 'other')


@pytest.mark.skipif(
    sys.platform == 'win32', reason='macOS and Linux only: HOME decides where ~ and the state folder are'
)
def test_default_places_follow_home_on_posix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('HOME', str(tmp_path))
    monkeypatch.delenv('XDG_STATE_HOME', raising=False)
    places = skill_sync.Places.default()
    assert places.record == tmp_path / '.local' / 'state' / 'dotfiles-agents' / 'skills-owned.json'
    assert places.legacy_lock == tmp_path / '.agents' / '.skill-lock.json'
