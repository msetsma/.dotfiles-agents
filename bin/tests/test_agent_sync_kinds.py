"""Offline tests for the per-kind switch (bin/agentsync/kinds.py).

Each kind gets a fixture holding items the engine manages plus a catalog that
no longer wants them. With the kind off nothing is written, removed, unloaded
or deleted; with it on the engine behaves as it always did.

Run with: uv run --with pytest --with tomlkit pytest bin/tests/test_agent_sync_kinds.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import agent_sync
import pytest
from agentsync import common, marketplace, serve as serve_mod, skillpacks
from agentsync.catalog import LOADERS, RETIRED_KINDS
from agentsync.instructions import render_instruction_block
from agentsync.kinds import ALL_ON, KINDS, Switch, load_switch, off_line, report_blocks
from agentsync.unmanaged import find_unmanaged


CLIENT = 'claude-code'


@dataclass(frozen=True)
class Case:
    """One client block with managed items the catalog no longer wants."""

    kind: str
    block: str
    cli: dict
    catalogs: dict = field(default_factory=dict)
    retired: dict = field(default_factory=dict)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(common.CONFIG, 'dry_run', False)
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path / 'state'))
    monkeypatch.setattr(common, 'CATALOG', tmp_path / 'catalog')
    (tmp_path / 'catalog').mkdir()


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list:
    """Every external command a syncer would run, recorded and not run."""
    recorded: list = []

    def fake_run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        recorded.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, '', '')

    monkeypatch.setattr(skillpacks, '_run', fake_run)
    monkeypatch.setattr(marketplace, 'run_plugin_cli', lambda cli, args: recorded.append(args))
    return recorded


def write_json(path: Path, doc: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding='utf-8')
    return str(path)


def link(entry: Path, source: Path, *, directory: bool) -> None:
    entry.parent.mkdir(parents=True, exist_ok=True)
    try:
        entry.symlink_to(source, target_is_directory=directory)
    except OSError as exc:  # symlinks unavailable (Windows without Developer Mode)
        pytest.skip(f'symlinks unsupported: {exc}')


def snapshot(root: Path) -> dict[str, object]:
    """Every file and link under ``root``: its bytes, or where the link points."""
    found: dict[str, object] = {}
    for path in sorted(root.rglob('*')):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            found[name] = ('link', str(path.readlink()))
        elif path.is_file():
            found[name] = path.read_bytes()
    return found


# --------------------------------------------------------------------------- #
# one fixture per kind
# --------------------------------------------------------------------------- #
def mcp_case(tmp: Path) -> Case:
    path = write_json(tmp / 'c.json', {'mcpServers': {'old': {'command': 'x'}, 'hand': {'command': 'y'}}})
    new = {'name': 'new', 'kind': 'local', 'command': 'n', 'args': [], 'env': {}, 'clients': [CLIENT]}
    cli = {'path': path, 'format': 'json', 'container': ['mcpServers'], 'style': 'claude-code'}
    return Case('mcp', 'mcp', cli, {'mcp': {'new': new}}, {'mcp': ['old']})


def skills_case(tmp: Path) -> Case:
    source = common.CATALOG / 'skills' / 'gone'
    source.mkdir(parents=True)
    (source / 'SKILL.md').write_text('x', encoding='utf-8')
    link(tmp / 'skills' / 'gone', source, directory=True)
    return Case('skills', 'skills', {'path': str(tmp / 'skills')})


def skillpacks_case(tmp: Path) -> Case:
    pack = {'name': 'p', 'clients': [CLIENT], 'repo': 'me/pack', 'ref': 'dist', 'npx': ['npx']}
    return Case('skillpacks', 'skillpacks', {'path': str(tmp / 'packs'), 'agent': CLIENT}, {'skillpacks': {'p': pack}})


def plugins_case(tmp: Path) -> Case:
    source = common.CATALOG / 'plugins' / 'gone.ts'
    source.parent.mkdir(parents=True)
    source.write_text('x', encoding='utf-8')
    link(tmp / 'plugins' / 'gone.ts', source, directory=False)
    return Case('plugins', 'plugins', {'path': str(tmp / 'plugins')})


def marketplace_case(tmp: Path) -> Case:
    doc = {'enabledPlugins': {'old@m': True}, 'extraKnownMarketplaces': {'m': {'source': {'source': 'git'}}}}
    cli = {'path': write_json(tmp / 'settings.json', doc), 'style': 'marketplace', 'command': ['claude', 'plugin']}
    return Case('marketplace', 'plugins', cli, retired={'plugins': ['old']})


def hooks_case(tmp: Path) -> Case:
    group = {'matcher': '', 'hooks': [{'type': 'command', 'command': 'old-cmd'}]}
    path = write_json(tmp / 'hooks.json', {'hooks': {'Stop': [group]}})
    cli = {'path': path, 'format': 'json', 'container': ['hooks'], 'style': 'claude-code'}
    return Case('hooks', 'hooks', cli, retired={'hook_commands': ['old-cmd']})


def instructions_case(tmp: Path) -> Case:
    target = tmp / 'CLAUDE.md'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(f'# mine\n\n{render_instruction_block({"old": "body"})}\n', encoding='utf-8')
    return Case('instructions', 'instructions', {'path': str(target)})


def packages_case(tmp: Path) -> Case:
    path = write_json(tmp / 'pi.json', {'packages': ['npm:old@1', 'npm:keep']})
    return Case('packages', 'packages', {'path': path}, retired={'packages': ['npm:old']})


CASES: dict[str, Callable[[Path], Case]] = {
    'mcp': mcp_case,
    'skills': skills_case,
    'skillpacks': skillpacks_case,
    'plugins': plugins_case,
    'marketplace': marketplace_case,
    'hooks': hooks_case,
    'instructions': instructions_case,
    'packages': packages_case,
}


def run(case: Case, switch: Switch | None = None) -> bool:
    catalogs = {**{kind: {} for kind in LOADERS}, **case.catalogs}
    retired = {**{kind: [] for kind in RETIRED_KINDS}, **case.retired}
    blocks = {case.block: case.cli}
    if switch is None:
        return agent_sync.sync_client(CLIENT, blocks, catalogs, retired)
    return agent_sync.sync_client(CLIENT, blocks, catalogs, retired, switch)


# --------------------------------------------------------------------------- #
# the syncer and its retirement pass
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize('kind', sorted(CASES))
def test_kind_off_writes_and_removes_nothing(
    kind: str, tmp_path: Path, calls: list, capsys: pytest.CaptureFixture[str]
) -> None:
    case = CASES[kind](tmp_path / 'home')
    before = snapshot(tmp_path)
    assert run(case, Switch(off=frozenset({kind}))) is False
    assert snapshot(tmp_path) == before
    assert calls == []
    out = capsys.readouterr().out
    assert out == off_line(CLIENT, kind) + '\n'
    assert 'no changes' not in out


@pytest.mark.parametrize('kind', sorted(CASES))
def test_kind_on_behaves_as_before(kind: str, tmp_path: Path, calls: list) -> None:
    case = CASES[kind](tmp_path / 'home')
    before = snapshot(tmp_path)
    assert run(case) is True
    assert (snapshot(tmp_path), calls) != (before, [])


@pytest.mark.parametrize('kind', sorted(CASES))
def test_another_kind_off_leaves_this_one_on(kind: str, tmp_path: Path, calls: list) -> None:
    other = next(name for name in sorted(KINDS) if name != kind)
    case = CASES[kind](tmp_path / 'home')
    before = snapshot(tmp_path)
    assert run(case, Switch(off=frozenset({other}))) is True
    assert (snapshot(tmp_path), calls) != (before, [])


def test_dry_run_names_the_kind_that_is_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(common.CONFIG, 'dry_run', True)
    assert run(mcp_case(tmp_path), Switch(off=frozenset({'mcp'}))) is False
    out = capsys.readouterr().out
    assert out.splitlines() == [f'[{CLIENT}] mcp: off in catalog/local.toml [kinds]; nothing read, written or removed']


# --------------------------------------------------------------------------- #
# the service reconciler (macOS only, so the platform is faked)
# --------------------------------------------------------------------------- #
@pytest.fixture
def launchctl(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, ...]]:
    recorded: list[tuple[str, ...]] = []

    def fake(*args: str) -> bool:
        recorded.append(args)
        return True

    monkeypatch.setattr(serve_mod, '_launchctl', fake)
    monkeypatch.setattr(serve_mod, '_domain', lambda: 'gui/501')
    return recorded


def stale_agent(tmp_path: Path) -> Callable[[dict], bool]:
    """A LaunchAgents folder holding a plist for a server the catalog dropped."""
    agents = tmp_path / 'LaunchAgents'
    agents.mkdir()
    (agents / 'local.mcp.gone.plist').write_bytes(b'old')
    return lambda mcp: serve_mod.sync_serve(mcp, agents, tmp_path / 'logs')


def test_serve_off_unloads_and_deletes_nothing(
    tmp_path: Path, launchctl: list[tuple[str, ...]], capsys: pytest.CaptureFixture[str]
) -> None:
    reconcile = stale_agent(tmp_path)
    before = snapshot(tmp_path)
    off = Switch(off=frozenset({'serve'}))
    assert agent_sync.sync_served({}, off, platform='darwin', reconcile=reconcile) is False
    assert snapshot(tmp_path) == before
    assert launchctl == []
    assert capsys.readouterr().out == off_line('launchd', 'serve') + '\n'


def test_serve_on_still_unloads_and_deletes(tmp_path: Path, launchctl: list[tuple[str, ...]]) -> None:
    reconcile = stale_agent(tmp_path)
    assert agent_sync.sync_served({}, ALL_ON, platform='darwin', reconcile=reconcile) is True
    assert not (tmp_path / 'LaunchAgents' / 'local.mcp.gone.plist').exists()
    assert ('bootout', 'gui/501/local.mcp.gone') in launchctl


def test_serve_never_runs_off_macos(tmp_path: Path, launchctl: list[tuple[str, ...]]) -> None:
    reconcile = stale_agent(tmp_path)
    assert agent_sync.sync_served({}, ALL_ON, platform='win32', reconcile=reconcile) is False
    assert (tmp_path / 'LaunchAgents' / 'local.mcp.gone.plist').exists()
    assert launchctl == []


# --------------------------------------------------------------------------- #
# the unmanaged report
# --------------------------------------------------------------------------- #
def unmanaged(clients: dict, switch: Switch) -> list[tuple[str, str]]:
    catalogs = {kind: {} for kind in LOADERS}
    retired = {kind: [] for kind in RETIRED_KINDS}
    found = find_unmanaged(report_blocks(clients, switch), catalogs, retired, [])
    return [(item.kind, item.name) for item in found]


def test_report_skips_a_kind_that_is_off(tmp_path: Path) -> None:
    mcp = {'path': write_json(tmp_path / 'c.json', {'mcpServers': {'hand': {}}}), 'container': ['mcpServers']}
    hooks = {'path': write_json(tmp_path / 'h.json', {'hooks': {'Stop': [{'hooks': [{'command': 'mine'}]}]}})}
    clients = {CLIENT: {'mcp': mcp, 'hooks': {**hooks, 'container': ['hooks']}}}
    assert unmanaged(clients, ALL_ON) == [('hooks', 'mine'), ('mcp', 'hand')]
    assert unmanaged(clients, Switch(off=frozenset({'mcp'}))) == [('hooks', 'mine')]
    assert unmanaged(clients, Switch(off=frozenset({'hooks'}))) == [('mcp', 'hand')]


def test_report_tells_marketplace_plugins_from_linked_ones(tmp_path: Path) -> None:
    settings = write_json(tmp_path / 's.json', {'enabledPlugins': {'hand@m': True}})
    (tmp_path / 'plugins').mkdir()
    (tmp_path / 'plugins' / 'hand.ts').write_text('x', encoding='utf-8')
    clients = {
        'market': {'plugins': {'path': settings, 'style': 'marketplace'}},
        'linked': {'plugins': {'path': str(tmp_path / 'plugins')}},
    }
    assert unmanaged(clients, Switch(off=frozenset({'marketplace'}))) == [('plugins', 'hand.ts')]
    assert unmanaged(clients, Switch(off=frozenset({'plugins'}))) == [('plugins', 'hand@m')]


@pytest.mark.parametrize('off', ['skills', 'skillpacks'])
def test_report_needs_both_skill_kinds_to_sort_skill_folders(off: str, tmp_path: Path) -> None:
    (tmp_path / 'skills' / 'hand').mkdir(parents=True)
    (tmp_path / 'skills' / 'hand' / 'SKILL.md').write_text('x', encoding='utf-8')
    block = {'path': str(tmp_path / 'skills')}
    clients = {CLIENT: {'skills': block, 'skillpacks': block}}
    assert unmanaged(clients, ALL_ON) == [('skills', 'hand')]
    assert unmanaged(clients, Switch(off=frozenset({off}))) == []


def test_report_keeps_blocks_no_kind_owns(tmp_path: Path) -> None:
    path = tmp_path / 'config.toml'
    path.write_text('[plugins.hand]\n', encoding='utf-8')
    clients = {'codex': {'codex_plugins': {'path': str(path)}}}
    assert unmanaged(clients, Switch(off=frozenset(KINDS))) == [('plugins', 'hand')]


# --------------------------------------------------------------------------- #
# reading the switch from local.toml
# --------------------------------------------------------------------------- #
def test_every_kind_is_on_by_default() -> None:
    assert load_switch({}) == ALL_ON
    assert all(ALL_ON.is_on(kind) for kind in KINDS)
    assert set(KINDS) == {*CASES, 'serve', 'update'}


def test_local_toml_turns_kinds_off() -> None:
    switch = load_switch({'kinds': {'skills': False, 'serve': False, 'mcp': True}})
    assert switch == Switch(off=frozenset({'skills', 'serve'}))
    assert not switch.is_on('skills')
    assert switch.is_on('mcp')


def test_unknown_kind_is_an_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        load_switch({'kinds': {'skilz': False}})
    err = capsys.readouterr().err
    assert "unknown kind 'skilz'" in err
    assert 'catalog/local.toml [kinds]' in err
    assert all(kind in err for kind in KINDS)


@pytest.mark.parametrize('value', ['off', 0, None, []])
def test_a_kind_must_be_true_or_false(value: object, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        load_switch({'kinds': {'skills': value}})
    assert 'skills must be true or false' in capsys.readouterr().err


def test_kinds_must_be_a_table(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        load_switch({'kinds': ['skills']})
    assert '[kinds] must be a table' in capsys.readouterr().err


def test_asking_about_an_unlisted_kind_is_a_bug() -> None:
    with pytest.raises(KeyError):
        ALL_ON.is_on('skilz')


# --------------------------------------------------------------------------- #
# a whole run: what `agent-sync`, and so the updater's re-sync, does
# --------------------------------------------------------------------------- #
@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A catalog with one instructions client whose file holds a block the catalog dropped."""
    target = tmp_path / 'CLAUDE.md'
    target.write_text(f'{render_instruction_block({"old": "body"})}\n', encoding='utf-8')
    for name in ('paths.toml', 'retired.toml'):
        (common.CATALOG / name).write_text('', encoding='utf-8')
    (common.CATALOG / 'clients.toml').write_text(
        f'[{CLIENT}.instructions]\npath = "{target.as_posix()}"\n', encoding='utf-8'
    )
    monkeypatch.setattr(sys, 'argv', ['agent-sync'])
    # A whole run reaches the service reconciler on macOS: never the real one.
    monkeypatch.setattr(agent_sync, 'sync_serve', lambda mcp: False)
    return target


def test_run_with_the_kind_off_leaves_the_file_alone(machine: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (common.CATALOG / 'local.toml').write_text('[kinds]\ninstructions = false\n', encoding='utf-8')
    before = machine.read_bytes()
    assert agent_sync.main() == 0
    assert machine.read_bytes() == before
    assert off_line(CLIENT, 'instructions') in capsys.readouterr().out.splitlines()


def test_run_with_no_switch_removes_the_block(machine: Path) -> None:
    assert agent_sync.main() == 0
    assert not machine.exists()


def test_run_stops_on_an_unknown_kind(machine: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (common.CATALOG / 'local.toml').write_text('[kinds]\ninstruction = false\n', encoding='utf-8')
    before = machine.read_bytes()
    with pytest.raises(SystemExit):
        agent_sync.main()
    assert machine.read_bytes() == before
    assert "unknown kind 'instruction'" in capsys.readouterr().err
