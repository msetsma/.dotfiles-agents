"""Offline tests for the unmanaged report (bin/agentsync/unmanaged.py).

Run with: uv run --with pytest pytest bin/tests/test_agent_sync_unmanaged.py
"""

import json
from pathlib import Path

import pytest
from agentsync import common
from agentsync.unmanaged import Allow, Found, find_unmanaged, load_allowed


RETIRED: dict[str, list[str]] = {'mcp': [], 'skills': [], 'plugins': [], 'packages': [], 'hook_commands': []}
EMPTY: dict[str, dict] = {'mcp': {}, 'skills': {}, 'plugins': {}, 'packages': {}, 'hooks': {}, 'skillpacks': {}}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path / 'state'))
    monkeypatch.setattr(common, 'CATALOG', tmp_path / 'catalog')
    (tmp_path / 'catalog').mkdir()


def write(path: Path, doc: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding='utf-8')
    return str(path)


def add_skill(folder: Path) -> Path:
    folder.mkdir(parents=True)
    (folder / 'SKILL.md').write_text('x', encoding='utf-8')
    return folder


def names(found: list[Found]) -> list[tuple[str, str]]:
    return [(item.kind, item.name) for item in found]


def test_mcp_lists_servers_not_sent_to_this_client(tmp_path: Path) -> None:
    path = write(tmp_path / 'c.json', {'mcpServers': {'mine': {}, 'elsewhere': {}, 'extra': {}, 'old': {}}})
    catalogs = {**EMPTY, 'mcp': {'mine': {'clients': ['app']}, 'elsewhere': {'clients': ['other']}}}
    clients = {'app': {'mcp': {'path': path, 'container': ['mcpServers']}}}
    found = find_unmanaged(clients, catalogs, {**RETIRED, 'mcp': ['old']}, [])
    assert found == [Found('app', 'mcp', 'elsewhere'), Found('app', 'mcp', 'extra')]


def test_skills_skip_pack_copies_and_folders_without_a_skill(tmp_path: Path) -> None:
    base = tmp_path / 'skills'
    for name in ('by-hand', 'from-pack', 'retired-copy'):
        add_skill(base / name)
    (base / '.system').mkdir()
    entry = {'source': 'me/pack', 'ref': 'dist', 'skillFolderHash': '1'}
    write(tmp_path / 'state' / 'skills' / '.skill-lock.json', {'skills': {'from-pack': entry}})
    pack = {'name': 'p', 'clients': ['app'], 'repo': 'me/pack', 'ref': 'dist', 'npx': ['npx']}
    clients = {'app': {kind: {'path': str(base)} for kind in ('skills', 'skillpacks')}}
    found = find_unmanaged(clients, {**EMPTY, 'skillpacks': {'p': pack}}, {**RETIRED, 'skills': ['retired-copy']}, [])
    assert names(found) == [('skills', 'by-hand'), ('skills', 'retired-copy')]


def test_links_into_the_catalog_are_managed(tmp_path: Path) -> None:
    source = add_skill(tmp_path / 'catalog' / 'skills' / 'linked')
    foreign = add_skill(tmp_path / 'other' / 'foreign')
    base = tmp_path / 'skills'
    base.mkdir()
    try:
        (base / 'linked').symlink_to(source, target_is_directory=True)
        (base / 'foreign').symlink_to(foreign, target_is_directory=True)
    except OSError:
        pytest.skip('symlinks need a privilege here')
    found = find_unmanaged({'app': {'skills': {'path': str(base)}}}, EMPTY, RETIRED, [])
    assert names(found) == [('skills', 'foreign')]


def test_marketplace_plugins_and_their_marketplaces(tmp_path: Path) -> None:
    doc = {
        'enabledPlugins': {'mine@m1': True, 'extra@m2': True, 'old@m3': True},
        'extraKnownMarketplaces': {'m1': {}, 'm2': {}},
    }
    cli = {'path': write(tmp_path / 's.json', doc), 'style': 'marketplace'}
    catalogs = {**EMPTY, 'plugins': {'mine': {'clients': ['app'], 'id': 'mine@m1'}}}
    found = find_unmanaged({'app': {'plugins': cli}}, catalogs, {**RETIRED, 'plugins': ['old']}, [])
    assert names(found) == [('marketplaces', 'm2'), ('plugins', 'extra@m2')]


def test_plugin_files_by_hand(tmp_path: Path) -> None:
    base = tmp_path / 'plugins'
    base.mkdir()
    for name in ('hand.ts', 'notes.md'):
        (base / name).write_text('x', encoding='utf-8')
    found = find_unmanaged({'app': {'plugins': {'path': str(base)}}}, EMPTY, RETIRED, [])
    assert names(found) == [('plugins', 'hand.ts')]


def test_hooks_by_command(tmp_path: Path) -> None:
    hooks = [{'command': 'ours'}, {'command': 'theirs'}, {'command': 'old'}, {'type': 'prompt'}]
    cli = {'path': write(tmp_path / 'h.json', {'hooks': {'Stop': [{'hooks': hooks}]}}), 'container': ['hooks']}
    catalogs = {**EMPTY, 'hooks': {'x': {'clients': ['app'], 'command': 'ours'}}}
    found = find_unmanaged({'app': {'hooks': cli}}, catalogs, {**RETIRED, 'hook_commands': ['old']}, [])
    assert names(found) == [('hooks', '(prompt hook)'), ('hooks', 'theirs')]


def test_pi_packages_and_extensions(tmp_path: Path) -> None:
    doc = {'packages': ['npm:a@1', {'source': 'npm:b'}, 'npm:old']}
    (tmp_path / 'ext').mkdir()
    (tmp_path / 'ext' / 'x.ts').write_text('x', encoding='utf-8')
    cli = {'path': write(tmp_path / 'p.json', doc), 'extensions': str(tmp_path / 'ext')}
    catalogs = {**EMPTY, 'packages': {'a': {'clients': ['pi'], 'source': 'npm:a'}}}
    found = find_unmanaged({'pi': {'packages': cli}}, catalogs, {**RETIRED, 'packages': ['npm:old']}, [])
    assert names(found) == [('extensions', 'x.ts'), ('packages', 'npm:b')]


def test_codex_plugins_show_even_when_retired_and_can_be_allowed(tmp_path: Path) -> None:
    path = tmp_path / 'config.toml'
    path.write_text('[plugins."a@bundled"]\n[plugins."old@x"]\n[marketplaces.x]\n', encoding='utf-8')
    clients = {'codex': {'codex_plugins': {'path': str(path)}}}
    allowed = [Allow('codex', 'plugins', ('*@bundled',))]
    found = find_unmanaged(clients, EMPTY, {**RETIRED, 'plugins': ['old']}, allowed)
    assert names(found) == [('marketplaces', 'x'), ('plugins', 'old@x')]


def test_missing_client_files_are_empty(tmp_path: Path) -> None:
    gone = str(tmp_path / 'gone')
    blocks = {
        'mcp': {'path': f'{gone}.json', 'container': ['mcpServers']},
        'skills': {'path': gone},
        'codex_plugins': {'path': f'{gone}.toml'},
    }
    assert find_unmanaged({'app': blocks}, EMPTY, RETIRED, []) == []


def test_allow_entries_come_from_both_files_and_need_a_reason(tmp_path: Path) -> None:
    shared = '[[allow]]\nclient = "a"\nkind = "mcp"\nnames = ["x"]\nreason = "app"\n'
    (tmp_path / 'catalog' / 'external.toml').write_text(shared, encoding='utf-8')
    entry = {'client': 'b', 'kind': 'hooks', 'names': ['y'], 'reason': 'app'}
    assert load_allowed({'allow': [entry]}) == [Allow('a', 'mcp', ('x',)), Allow('b', 'hooks', ('y',))]
    with pytest.raises(SystemExit):
        load_allowed({'allow': [{**entry, 'reason': ''}]})
    with pytest.raises(SystemExit):
        load_allowed({'allow': [{**entry, 'names': 'y'}]})
