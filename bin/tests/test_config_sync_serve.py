"""Equivalence and fake-launchd tests for the serve LaunchAgent replacement."""

from __future__ import annotations

from pathlib import Path

import pytest
from agentkit import serve as new_serve
from agentkit.ownership import Record
from agentkit.source import load_source
from agentsync import catalog as old_catalog, common, serve as old_serve
from agentsync.catalog import load_mcp as old_load_mcp


def _make_catalog(root: Path, *, servers: dict[str, str]) -> Path:
    cat = root / 'catalog'
    (cat / 'mcp').mkdir(parents=True, exist_ok=True)
    for name, body in servers.items():
        (cat / 'mcp' / f'{name}.toml').write_text(body, encoding='utf-8')
    (cat / 'clients.toml').write_text(
        '[claude-code.mcp]\npath = "~/c.json"\nformat = "json"\ncontainer = ["mcpServers"]\nstyle = "claude-code"\n',
        encoding='utf-8',
    )
    (cat / 'paths.toml').write_text(
        '[commands]\nuv = "/shims/uv"\n[vars]\nAGENT_HOME = "/repo"\nSERVE_PATH = "/shims:/usr/bin"\n', encoding='utf-8'
    )
    (cat / 'retired.toml').write_text('mcp = []\n', encoding='utf-8')
    (cat / 'local.toml').write_text('[vars]\nMCP_SERVE_TOKEN = "tok-123"\n[kinds]\nserve = false\n', encoding='utf-8')
    return cat


SERVED = {
    'notes': (
        'name = "notes"\nclients = ["claude-code"]\n'
        '[launch]\ncommand = "uv"\nargs = ["run", "notes-mcp"]\n'
        '[serve]\nport = 8101\nargs = ["--transport", "http", "--port", "8101"]\n'
    )
}


def test_serve_plist_matches_engine_and_reconciles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cat = _make_catalog(tmp_path, servers=SERVED)
    monkeypatch.setattr(common, 'CATALOG', cat)
    monkeypatch.setattr(old_catalog, 'SERVE_PLATFORM', True)
    local = common.load_local()
    ctx = common.build_context(local)
    old_mcp = old_load_mcp(ctx, local)
    log_dir = tmp_path / 'logs'
    old_bytes = old_serve.render_plist(old_mcp['notes'], log_dir)

    calls: list[tuple[str, ...]] = []
    loaded: set[str] = set()

    def fake_launchctl(*args: str) -> bool:
        calls.append(args)
        if args[0] == 'print':
            return args[1].rpartition('/')[2] in loaded
        if args[0] == 'bootstrap':
            loaded.add(Path(args[2]).stem)
        elif args[0] == 'bootout':
            loaded.discard(args[1].rpartition('/')[2])
        return True

    monkeypatch.setattr(new_serve, '_launchctl', fake_launchctl)
    agents_dir = tmp_path / 'LaunchAgents'
    record_path = tmp_path / 'state' / 'config-owned.json'
    source = load_source(cat, 'darwin')

    # Non-darwin is a clean no-op.
    dirty_win, _ = new_serve.sync_serve(
        load_source(cat, 'win32'), Record(), record_path, dry_run=False, agents_dir=agents_dir, log_dir=log_dir
    )
    assert dirty_win is False
    assert not agents_dir.exists()

    # Darwin writes exact same plist bytes as old engine.
    dirty, rec = new_serve.sync_serve(
        source, Record(), record_path, dry_run=False, agents_dir=agents_dir, log_dir=log_dir
    )
    assert dirty is True
    plist = agents_dir / 'local.mcp.notes.plist'
    assert plist.read_bytes() == old_bytes

    # Second run changes nothing.
    dirty2, rec = new_serve.sync_serve(source, rec, record_path, dry_run=False, agents_dir=agents_dir, log_dir=log_dir)
    assert dirty2 is False

    # Removing server removes plist and boots it out.
    (cat / 'mcp' / 'notes.toml').unlink()
    dirty3, _ = new_serve.sync_serve(
        load_source(cat, 'darwin'), rec, record_path, dry_run=False, agents_dir=agents_dir, log_dir=log_dir
    )
    assert dirty3 is True
    assert not plist.exists()
