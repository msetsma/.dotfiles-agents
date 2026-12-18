"""Offline tests for skill packs (bin/agentsync/skillpacks.py). No npx, no network.

Run with: uv run --with pytest pytest bin/tests/test_agent_sync_skillpacks.py
"""

import json
import os
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from agentsync import common, skillpacks
from agentsync.skillpacks import Drift, Pack, PackUpdate, load_pack_targets, pack_drift, sync_skillpacks


GIT = shutil.which('git')
needs_git = pytest.mark.skipif(GIT is None, reason='git not found')
PACK = Pack(name='pstack-t3', repo='me/pack', ref='dist')
ITEM = {'name': 'pstack-t3', 'clients': ['claude-code', 'codex'], 'repo': 'me/pack', 'ref': 'dist', 'npx': ['npx']}


@pytest.fixture(autouse=True)
def _live_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(common.CONFIG, 'dry_run', False)
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path / 'state'))


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    calls: list[list[str]] = []

    def fake(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, '', '')

    monkeypatch.setattr(skillpacks, '_run', fake)
    return calls


def write_lock(skills: dict[str, str], repo: str = 'me/pack', ref: str = 'dist') -> None:
    entries = {n: {'source': repo, 'ref': ref, 'skillFolderHash': h} for n, h in skills.items()}
    path = Path(os.environ['XDG_STATE_HOME']) / 'skills' / '.skill-lock.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({'version': 3, 'skills': entries}), encoding='utf-8')


def add_skill(base: Path, name: str, text: str = 'x') -> None:
    (base / name).mkdir(parents=True, exist_ok=True)
    (base / name / 'SKILL.md').write_text(text, encoding='utf-8', newline='\n')


def git(repo: Path, *args: str) -> str:
    assert GIT is not None
    ident = ['-c', 'user.name=t', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false']
    argv = [GIT, '-C', str(repo), *ident, '-c', 'core.hooksPath=none', *args]
    return subprocess.run(argv, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    repo = tmp_path / 'origin'
    repo.mkdir()
    git(repo, 'init', '-q', '-b', 'dist')
    for name in ('keep', 'edit', 'fresh'):
        add_skill(repo / 'skills', name)
    (repo / 'README.md').write_text('not a skill', encoding='utf-8')
    add_skill(repo / 'skills' / 'keep' / 'templates', 'nested')  # material of `keep`, not a skill
    git(repo, 'add', '.')
    git(repo, 'commit', '-qm', 'x')
    return repo


def test_sync_installs_a_missing_pack_for_that_client_only(tmp_path: Path, runs: list[list[str]]) -> None:
    cli = {'path': str(tmp_path / 'skills'), 'agent': 'codex'}
    assert sync_skillpacks('codex', cli, {'pstack-t3': ITEM})
    assert len(runs) == 1
    assert 'me/pack#dist' in runs[0]
    assert runs[0][runs[0].index('--agent') + 1] == 'codex'
    assert '--copy' in runs[0]


def test_sync_is_quiet_when_every_skill_is_present_and_repairs_a_gap(tmp_path: Path, runs: list[list[str]]) -> None:
    base = tmp_path / 'skills'
    cli = {'path': str(base), 'agent': 'claude-code'}
    write_lock({'a': '1', 'b': '2'})
    add_skill(base, 'a')
    add_skill(base, 'b')
    assert not sync_skillpacks('claude-code', cli, {'pstack-t3': ITEM})
    assert runs == []
    shutil.rmtree(base / 'b')
    assert sync_skillpacks('claude-code', cli, {'pstack-t3': ITEM})
    assert len(runs) == 1


def test_sync_ignores_skills_locked_from_another_source(tmp_path: Path, runs: list[list[str]]) -> None:
    write_lock({'a': '1'}, repo='cursor/plugins')
    add_skill(tmp_path / 'skills', 'a')
    cli = {'path': str(tmp_path / 'skills'), 'agent': 'codex'}
    assert sync_skillpacks('codex', cli, {'pstack-t3': ITEM})
    assert len(runs) == 1


def test_dry_run_and_unlisted_client_install_nothing(
    tmp_path: Path, runs: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    cli = {'path': str(tmp_path / 'skills'), 'agent': 'pi'}
    assert not sync_skillpacks('pi', cli, {'pstack-t3': ITEM})
    monkeypatch.setattr(common.CONFIG, 'dry_run', True)
    assert sync_skillpacks('codex', cli, {'pstack-t3': ITEM})
    assert runs == []


@needs_git
def test_drift_names_new_changed_and_gone_skills(origin: Path) -> None:
    keep = git(origin, 'rev-parse', 'HEAD:skills/keep')
    write_lock({'keep': keep, 'edit': '0' * 40, 'old': '1' * 40})
    drift = pack_drift(PACK, url=origin.as_uri())
    assert drift == Drift(new=('fresh',), changed=('edit',), gone=('old',))
    assert str(drift) == '1 new, 1 changed, 1 removed upstream'


@needs_git
def test_unreadable_or_empty_branch_is_not_drift(origin: Path) -> None:
    write_lock({'keep': '0' * 40})
    assert pack_drift(Pack('p', 'me/pack', 'nope'), url=origin.as_uri()) is None
    git(origin, 'rm', '-rq', 'skills')
    git(origin, 'commit', '-qm', 'empty')
    assert pack_drift(PACK, url=origin.as_uri()) is None


def test_update_removes_only_what_the_branch_dropped(runs: list[list[str]]) -> None:
    assert PackUpdate(PACK, ('claude-code', 'codex'), Drift(changed=('a',), gone=('old',))).apply() == []
    assert runs[0][runs[0].index('--agent') + 1 :][:2] == ['claude-code', 'codex']
    assert runs[1][runs[1].index('remove') :] == ['remove', 'old', '--global', '--yes']


def test_failed_install_is_reported_and_removes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Sequence[str]] = []

    def fail(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 1, '', 'boom\n')

    monkeypatch.setattr(skillpacks, '_run', fail)
    assert PackUpdate(PACK, ('codex',), Drift(gone=('old',))).apply() == ['pstack-t3: skills add failed: boom']
    assert len(calls) == 1


def test_targets_follow_the_profile_and_the_npx_mapping(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(common, 'CATALOG', tmp_path)
    (tmp_path / 'skillpacks').mkdir()
    (tmp_path / 'skillpacks' / 'p.toml').write_text(
        'name = "p"\nrepo = "me/pack"\nref = "dist"\nclients = ["claude-code", "codex"]\n', encoding='utf-8'
    )
    (tmp_path / 'clients.toml').write_text(
        '[claude-code.skillpacks]\npath = "~/a"\nagent = "claude-code"\n[codex.skillpacks]\npath = "~/b"\nagent = "codex"\n',
        encoding='utf-8',
    )
    ctx = {'commands': {'npx': ['cmd', '/c', 'npx']}}
    [(name, _, pack, agents)] = load_pack_targets({'profile': {'clients': ['codex']}}, ctx)
    assert (name, agents) == ('p', ('codex',))
    assert pack == Pack('p', 'me/pack', 'dist', ('cmd', '/c', 'npx'))
    assert load_pack_targets({'profile': {'clients': ['codex'], 'exclude': ['p']}}, ctx) == []
