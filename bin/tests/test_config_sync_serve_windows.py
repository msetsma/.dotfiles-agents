"""Shared servers on Windows: task and job files, start/stop order, and what each client is given."""

from __future__ import annotations

import json
import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path

import config_sync
import pytest
from agentkit import one_run, serve_windows
from agentkit.errors import CatalogError, SyncError


NOTES = """name = "notes"
clients = ["claude-code", "claude-desktop", "codex", "antigravity"]
[launch]
command = "uv"
args = ["run", "notes-mcp"]
[env]
VAULT_PATH = "/vault"
[serve]
platforms = ["darwin", "win32"]
port = 8103
args = ["--transport", "http"]
[serve.win32]
cwd = "${AGENT_HOME}/vendor/notes"
launch = ["${AGENT_HOME}/vendor/notes/python.exe", "-m", "notes"]
setup = [["uv", "sync"]]
"""
LOCAL = '[vars]\nMCP_SERVE_TOKEN = "tok-123"\nSERVE_PYTHON = "/py/pythonw.exe"\n'


class FakeWindows:
    """Task Scheduler and the ports its tasks open."""

    def __init__(self) -> None:
        self.tasks: dict[str, bool] = {}
        self.running: set[str] = set()
        self.log: list[str] = []
        self.setup_code = 0
        self.interrupt: type[BaseException] | None = None

    def schtasks(self, *args: str) -> subprocess.CompletedProcess[str]:
        verb, name = args[0], next(a for a in args if a.startswith('\\agentkit\\')).rpartition('\\')[2]
        self.log.append(verb if verb != '/Change' else args[-1])
        known = name in self.tasks
        if verb == '/Create':
            self.tasks[name] = known = True
        elif verb == '/Run' and known:
            self.running.add(name)
        elif verb == '/End':
            self.running.discard(name)
        elif verb == '/Delete' and known:
            del self.tasks[name]
        elif verb == '/Change' and known:
            self.tasks[name] = args[-1] == '/ENABLE'
        xml = '' if self.tasks.get(name, True) else '<Settings><Enabled>false</Enabled></Settings>'
        return subprocess.CompletedProcess(args, 0 if known else 1, xml, '')

    def run_setup(self, job: serve_windows.Job) -> None:
        self.log.append('setup')
        if self.interrupt:
            raise self.interrupt
        if self.setup_code:
            raise SyncError(f'{job.name}: setup failed')


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> FakeWindows:
    fake = FakeWindows()
    monkeypatch.setattr(serve_windows, '_schtasks', fake.schtasks)
    monkeypatch.setattr(serve_windows, '_run_setup', fake.run_setup)
    monkeypatch.setattr(serve_windows, '_listening', lambda _port: bool(fake.running))
    return fake


@pytest.fixture
def sync(tmp_path: Path) -> Callable[..., bool]:
    cat = tmp_path / 'catalog'
    (cat / 'mcp').mkdir(parents=True)
    home = tmp_path.as_posix()
    blocks = [
        ('claude-code', 'code.json', 'json', 'mcpServers'),
        ('claude-desktop', 'desktop.json', 'json', 'mcpServers'),
        ('codex', 'codex.toml', 'toml', 'mcp_servers'),
        ('antigravity', 'antigravity.json', 'json', 'mcpServers'),
    ]
    (cat / 'clients.toml').write_text(
        '\n'.join(
            f'[{client}.mcp]\npath = "{home}/{file}"\nformat = "{fmt}"\ncontainer = ["{key}"]\nstyle = "{client}"'
            for client, file, fmt, key in blocks
        ),
        encoding='utf-8',
    )
    (cat / 'paths.toml').write_text('[commands]\nuv = "/shims/uv"\n[vars]\nAGENT_HOME = "/repo"\n', encoding='utf-8')
    (cat / 'local.toml').write_text(LOCAL, encoding='utf-8')
    (cat / 'mcp' / 'notes.toml').write_text(NOTES, encoding='utf-8')

    def run(*, dry_run: bool = False) -> bool:
        places = config_sync.Places(cat, tmp_path / 'state', platform='win32')
        return config_sync.run(places, dry_run=dry_run, kinds=('serve', 'mcp'), within=tmp_path)

    return run


def test_job_and_task_files(tmp_path: Path, windows: FakeWindows, sync: Callable[..., bool]) -> None:
    assert sync(dry_run=True) is True
    assert windows.log == []
    assert sync() is True
    job = json.loads((tmp_path / 'state/serve/notes.json').read_text(encoding='utf-8'))
    assert job['command'] == ['/repo/vendor/notes/python.exe', '-m', 'notes', '--transport', 'http']
    assert job['env'] == {'VAULT_PATH': '/vault', 'MCP_BEARER_TOKEN': 'tok-123'}
    xml = (tmp_path / 'state/serve/notes.xml').read_text(encoding='utf-16')
    assert 'tok-123' not in xml
    assert '<Command>/py/pythonw.exe</Command>' in xml
    assert '<MultipleInstancesPolicy>IgnoreNew<' in xml
    assert '<ExecutionTimeLimit>PT0S<' in xml
    assert '<LogonTrigger>' in xml


def test_no_client_starts_its_own_copy(tmp_path: Path, windows: FakeWindows, sync: Callable[..., bool]) -> None:
    (tmp_path / 'antigravity.json').touch()  # Antigravity creates its config empty.
    sync()
    headers = {'Authorization': 'Bearer tok-123'}
    url = 'http://127.0.0.1:8103/mcp'
    code = json.loads((tmp_path / 'code.json').read_text(encoding='utf-8'))
    codex = tomllib.loads((tmp_path / 'codex.toml').read_text(encoding='utf-8'))
    desktop = json.loads((tmp_path / 'desktop.json').read_text(encoding='utf-8'))
    antigravity = json.loads((tmp_path / 'antigravity.json').read_text(encoding='utf-8'))
    assert code['mcpServers']['notes'] == {'type': 'http', 'url': url, 'headers': headers}
    assert antigravity['mcpServers']['notes'] == {'serverUrl': url, 'headers': headers}
    assert codex['mcp_servers']['notes'] == {'url': url, 'http_headers': headers}
    assert desktop['mcpServers']['notes'] == {
        'command': '/py/pythonw.exe',
        'args': ['/repo/bin/mcp_bridge.py', (tmp_path / 'state/serve/notes.json').as_posix()],
    }


def test_unchanged_sync_leaves_the_server_alone(windows: FakeWindows, sync: Callable[..., bool]) -> None:
    sync()
    windows.log.clear()
    assert sync() is False
    assert windows.log == ['/Query']


def test_change_restarts_once_and_stopped_server_is_started(
    tmp_path: Path, windows: FakeWindows, sync: Callable[..., bool]
) -> None:
    sync()
    (tmp_path / 'catalog/mcp/notes.toml').write_text(NOTES.replace('/vault', '/other'), encoding='utf-8')
    windows.log.clear()
    assert sync() is True
    assert windows.log == ['/DISABLE', '/End', 'setup', '/Create', '/ENABLE', '/Run']
    windows.running.clear()
    assert sync() is True
    assert windows.running == {'notes'}


def test_failed_setup_puts_the_old_task_back(tmp_path: Path, windows: FakeWindows, sync: Callable[..., bool]) -> None:
    sync()
    (tmp_path / 'catalog/mcp/notes.toml').write_text(NOTES.replace('/vault', '/other'), encoding='utf-8')
    windows.setup_code = 1
    with pytest.raises(SyncError, match='setup failed'):
        sync()
    assert windows.tasks == {'notes': True}
    assert '/vault' in (tmp_path / 'state/serve/notes.json').read_text(encoding='utf-8')


@pytest.mark.parametrize('stopped_by', [KeyboardInterrupt, PermissionError])
def test_interrupted_sync_leaves_the_task_on(
    tmp_path: Path, windows: FakeWindows, sync: Callable[..., bool], stopped_by: type[BaseException]
) -> None:
    sync()
    (tmp_path / 'catalog/mcp/notes.toml').write_text(NOTES.replace('/vault', '/other'), encoding='utf-8')
    windows.interrupt = stopped_by
    with pytest.raises(stopped_by):
        sync()
    assert windows.tasks == {'notes': True}


def test_disabled_task_is_put_back_though_its_server_still_runs(
    windows: FakeWindows, sync: Callable[..., bool]
) -> None:
    sync()
    windows.tasks['notes'] = False
    assert sync() is True
    assert windows.tasks == {'notes': True}


def test_missing_setup_program_is_a_clear_error() -> None:
    job = serve_windows.Job('notes', 1, '', '', (('no-such-program-here',),))
    with pytest.raises(SyncError, match='no-such-program-here'):
        serve_windows._run_setup(job)


def test_second_sync_waits_for_the_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(one_run, 'WAIT_SECONDS', 0.3)
    with one_run.one_run(tmp_path), pytest.raises(SyncError, match='another sync'), one_run.one_run(tmp_path):
        pass
    with one_run.one_run(tmp_path):
        pass


def test_unserving_removes_the_task_and_returns_to_stdio(
    tmp_path: Path, windows: FakeWindows, sync: Callable[..., bool]
) -> None:
    sync()
    stdio = NOTES.replace('"darwin", "win32"', '"darwin"')
    (tmp_path / 'catalog/mcp/notes.toml').write_text(stdio, encoding='utf-8')
    assert sync() is True
    assert windows.tasks == {}
    assert list((tmp_path / 'state/serve').iterdir()) == []
    codex = tomllib.loads((tmp_path / 'codex.toml').read_text(encoding='utf-8'))
    assert codex['mcp_servers']['notes'] == {
        'command': '/shims/uv',
        'args': ['run', 'notes-mcp'],
        'env': {'VAULT_PATH': '/vault'},
    }


@pytest.mark.parametrize(
    ('change', 'message'),
    [(('"win32"]', '"win"]'), 'platforms'), (('cwd = "${AGENT_HOME}/vendor/notes"\n', ''), 'cwd')],
)
def test_bad_serve_tables_are_refused(
    tmp_path: Path, windows: FakeWindows, sync: Callable[..., bool], change: tuple[str, str], message: str
) -> None:
    (tmp_path / 'catalog/mcp/notes.toml').write_text(NOTES.replace(*change), encoding='utf-8')
    with pytest.raises(CatalogError, match=message):
        sync()
