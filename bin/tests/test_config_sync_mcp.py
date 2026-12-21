"""Equivalence, macOS serve, JSONC refusal and handover tests for the MCP replacement."""

from __future__ import annotations

import json
import logging
import tomllib
from collections.abc import Sequence
from pathlib import Path

import config_sync
import pytest
from agentkit.errors import CatalogError
from agentsync import catalog as old_catalog, common
from agentsync.catalog import load_catalogs, load_retired
from agentsync.mcp import MCP_SYNCERS, mcp_client_kind, render as old_render


def _setup_catalog(
    root: Path, *, servers: dict[str, str], retired: Sequence[str] = (), local: str = '', paths: str = ''
) -> Path:
    cat = root / 'catalog'
    (cat / 'mcp').mkdir(parents=True, exist_ok=True)
    for name, body in servers.items():
        (cat / 'mcp' / f'{name}.toml').write_text(body, encoding='utf-8')
    home = root / 'home'
    clients = (
        f'[claude-code.mcp]\npath = "{(home / ".claude.json").as_posix()}"\nformat = "json"\n'
        'container = ["mcpServers"]\nstyle = "claude-code"\n\n'
        f'[claude-desktop.mcp]\npath = "{(home / "claude_desktop.json").as_posix()}"\nformat = "json"\n'
        'container = ["mcpServers"]\nstyle = "claude-desktop"\ninject_path = "/shims:/usr/bin"\n\n'
        f'[codex.mcp]\npath = "{(home / "codex.toml").as_posix()}"\nformat = "toml"\n'
        'container = ["mcp_servers"]\nstyle = "codex"\n'
    )
    (cat / 'clients.toml').write_text(clients, encoding='utf-8')
    default_paths = '[commands]\nuv = "/shims/uv"\nnpx = ["cmd", "/c", "npx"]\n\n[vars]\nAGENT_HOME = "/repo"\nSERVE_PATH = "/shims:/usr/bin"\n'
    (cat / 'paths.toml').write_text(paths or default_paths, encoding='utf-8')
    ret = ', '.join(f'"{r}"' for r in retired)
    (cat / 'retired.toml').write_text(f'mcp = [{ret}]\n', encoding='utf-8')
    (cat / 'local.toml').write_text(local, encoding='utf-8')
    return cat


def _run_old(monkeypatch: pytest.MonkeyPatch, cat: Path, *, darwin: bool = False) -> None:
    monkeypatch.setattr(common, 'CATALOG', cat)
    monkeypatch.setattr(common.CONFIG, 'dry_run', False)
    monkeypatch.setattr(old_catalog, 'SERVE_PLATFORM', darwin)
    local = common.load_local()
    ctx = common.build_context(local)
    cats = load_catalogs(ctx, local, local.get('profile', {}))
    clients = common.load_toml(cat / 'clients.toml')
    retired = load_retired(cat / 'retired.toml', ctx)
    for client, blocks in clients.items():
        cli = blocks['mcp']
        desired = {n: old_render(s, cli, client) for n, s in cats['mcp'].items() if client in s['clients']}
        MCP_SYNCERS[mcp_client_kind(cli)](client, cli, desired, retired['mcp'])


def _run_new(root: Path, cat: Path, *, platform: str = 'win32', dry_run: bool = False) -> bool:
    places = config_sync.Places(cat, root / 'state', platform=platform)
    return config_sync.run(places, dry_run=dry_run, kinds=('mcp',), within=root)


def _parsed_state(root: Path) -> dict[str, object]:
    home = root / 'home'
    out: dict[str, object] = {}
    for name in ('.claude.json', 'claude_desktop.json'):
        p = home / name
        out[name] = json.loads(p.read_text(encoding='utf-8')) if p.exists() else None
    codex = home / 'codex.toml'
    out['codex.toml'] = tomllib.loads(codex.read_text(encoding='utf-8')) if codex.exists() else None
    return out


SAMPLE_SERVERS = {
    'notes': (
        'name = "notes"\nclients = ["claude-code", "claude-desktop", "codex"]\n'
        '[launch]\ncommand = "uv"\nargs = ["run", "--directory", "${AGENT_HOME}/vendor/notes", "notes-mcp"]\n'
        '[env]\nAPI_KEY = "${MY_API_KEY}"\n'
        '[extra.claude-code]\ndefer_loading = true\n'
        '[serve]\nport = 8101\nclients = ["claude-code"]\n'
    ),
    'npm-srv': (
        'name = "npm-srv"\nclients = ["claude-code", "codex"]\n'
        '[launch]\ncommand = "npx"\nargs = ["-y", "{{package}}"]\n'
        '[package]\nmanager = "npm"\nname = "@scope/tool"\nref = "1.2.3"\n'
    ),
    'remote-srv': (
        'name = "remote-srv"\nkind = "remote"\nclients = ["claude-code", "claude-desktop", "codex"]\n'
        '[remote]\nurl = "https://example.invalid/mcp"\n[remote.headers]\nX-Key = "${REMOTE_KEY}"\n'
    ),
}


@pytest.mark.parametrize('platform', ['win32', 'darwin'])
def test_mcp_equivalence_empty_populated_drifted_and_handmade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    local = '[vars]\nMCP_SERVE_TOKEN = "tok-secret-123"\n[kinds]\nmcp = false\n'
    old_root = tmp_path / f'{platform}-old'
    new_root = tmp_path / f'{platform}-new'
    old_cat = _setup_catalog(old_root, servers=SAMPLE_SERVERS, retired=['old-srv'], local=local)
    new_cat = _setup_catalog(new_root, servers=SAMPLE_SERVERS, retired=['old-srv'], local=local)

    # Seed hand-made neighbours, a retired server, a drifted server with a stale key, and Codex tool approvals.
    for root in (old_root, new_root):
        home = root / 'home'
        home.mkdir(parents=True, exist_ok=True)
        (home / '.claude.json').write_text(
            json.dumps(
                {
                    'other': 1,
                    'mcpServers': {
                        'handmade': {'type': 'stdio', 'command': 'my-bin', 'args': []},
                        'old-srv': {'type': 'stdio', 'command': 'gone', 'args': []},
                        'notes': {'type': 'stdio', 'command': 'stale', 'args': [], 'stale_key': True},
                    },
                }
            ),
            encoding='utf-8',
        )
        (home / 'codex.toml').write_text(
            '[mcp_servers.handmade]\ncommand = "my-bin"\nargs = []\n\n'
            '[mcp_servers.old-srv]\ncommand = "gone"\nargs = []\n\n'
            '[mcp_servers.notes]\ncommand = "stale"\nargs = []\nstale_key = true\n\n'
            '[mcp_servers.notes.tools.search]\napproval_mode = "approve"\n',
            encoding='utf-8',
        )

    _run_old(monkeypatch, old_cat, darwin=(platform == 'darwin'))
    _run_new(new_root, new_cat, platform=platform)

    assert _parsed_state(new_root) == _parsed_state(old_root)
    # Codex tool approval survived.
    codex_doc = _parsed_state(new_root)['codex.toml']
    assert isinstance(codex_doc, dict)
    assert codex_doc['mcp_servers']['notes']['tools']['search']['approval_mode'] == 'approve'
    # Unresolved ${VAR} kept verbatim.
    claude_doc = _parsed_state(new_root)['.claude.json']
    assert isinstance(claude_doc, dict)
    assert claude_doc['mcpServers']['remote-srv']['headers']['X-Key'] == '${REMOTE_KEY}'
    if platform == 'darwin':
        assert claude_doc['mcpServers']['notes']['type'] == 'http'
        assert claude_doc['mcpServers']['notes']['headers'] == {'Authorization': 'Bearer tok-secret-123'}
    else:
        assert claude_doc['mcpServers']['notes']['type'] == 'stdio'
        assert claude_doc['mcpServers']['notes']['env']['API_KEY'] == '${MY_API_KEY}'
    # Second apply changes nothing.
    assert _run_new(new_root, new_cat, platform=platform) is False


def test_mcp_ownership_removes_dropped_and_profile_excluded(tmp_path: Path) -> None:
    servers = {
        'keep': 'name = "keep"\nclients = ["claude-code", "codex"]\n[launch]\ncommand = "uv"\nargs = ["keep"]\n',
        'drop': 'name = "drop"\nclients = ["claude-code", "codex"]\n[launch]\ncommand = "uv"\nargs = ["drop"]\n',
        'pers': 'name = "pers"\ntags = ["personal"]\nclients = ["claude-code", "codex"]\n[launch]\ncommand = "uv"\nargs = ["pers"]\n',
    }
    cat = _setup_catalog(tmp_path, servers=servers, local='[kinds]\nmcp = false\n')
    home = tmp_path / 'home'
    home.mkdir(parents=True, exist_ok=True)
    (home / '.claude.json').write_text(json.dumps({'mcpServers': {'hand': {'command': 'x'}}}), encoding='utf-8')
    assert _run_new(tmp_path, cat) is True

    # Drop 'drop' from catalog and exclude 'personal' via profile without touching retired.toml.
    (cat / 'mcp' / 'drop.toml').unlink()
    (cat / 'local.toml').write_text('[profile]\nexclude_tags = ["personal"]\n[kinds]\nmcp = false\n', encoding='utf-8')
    assert _run_new(tmp_path, cat) is True
    state = _parsed_state(tmp_path)
    claude_doc = state['.claude.json']
    codex_doc = state['codex.toml']
    assert isinstance(claude_doc, dict)
    assert isinstance(codex_doc, dict)
    assert set(claude_doc['mcpServers']) == {'hand', 'keep'}
    assert set(codex_doc['mcp_servers']) == {'keep'}
    assert _run_new(tmp_path, cat) is False


def test_mcp_refuses_commented_jsonc_without_logging_tokens(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    cat = _setup_catalog(
        tmp_path,
        servers={'notes': SAMPLE_SERVERS['notes']},
        local='[vars]\nMCP_SERVE_TOKEN = "super-secret-token-value"\n[kinds]\nmcp = false\n',
    )
    home = tmp_path / 'home'
    home.mkdir(parents=True, exist_ok=True)
    raw = '// keep my comment\n{"mcpServers": {}}\n'
    (home / '.claude.json').write_text(raw, encoding='utf-8')

    with caplog.at_level(logging.INFO, logger='agentkit'):
        _run_new(tmp_path, cat, platform='darwin')

    assert (home / '.claude.json').read_text(encoding='utf-8') == raw
    assert 'super-secret-token-value' not in caplog.text
    assert 'Bearer' not in caplog.text


def test_mcp_handover_and_serve_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cat = _setup_catalog(tmp_path, servers={'npm-srv': SAMPLE_SERVERS['npm-srv']}, local='[kinds]\nmcp = true\n')
    assert _run_new(tmp_path, cat) is False
    assert not (tmp_path / 'home' / '.claude.json').exists()

    _run_old(monkeypatch, cat)
    before = _parsed_state(tmp_path)
    (cat / 'local.toml').write_text('[kinds]\nmcp = false\n', encoding='utf-8')
    assert _run_new(tmp_path, cat, dry_run=True) is False
    assert _run_new(tmp_path, cat) is False
    assert _parsed_state(tmp_path) == before

    # Reserved port 8181 on darwin fails validation.
    bad_cat = _setup_catalog(
        tmp_path / 'bad',
        servers={
            'bad': 'name = "bad"\nclients = ["claude-code"]\n[launch]\ncommand = "uv"\nargs = []\n[serve]\nport = 8181\n'
        },
        local='[vars]\nMCP_SERVE_TOKEN = "t"\n[kinds]\nmcp = false\n',
    )
    with pytest.raises(CatalogError, match='8181'):
        _run_new(tmp_path / 'bad', bad_cat, platform='darwin')
