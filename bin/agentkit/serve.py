"""Served MCP servers: one macOS launchd LaunchAgent per server with ``[serve]``.

Each plist is written mode 0600 because its environment holds ``MCP_BEARER_TOKEN``.
No-op on non-macOS platforms.
"""

from __future__ import annotations

import logging
import os
import plistlib
import subprocess
import time
from pathlib import Path

from .errors import SyncError
from .mcp import Server, load_servers
from .ownership import Record, save_record
from .report import Diff, log_diff
from .source import Source


__all__ = ['KIND', 'LABEL_PREFIX', 'render_plist', 'sync_serve']

KIND = 'serve'
LABEL_PREFIX = 'local.mcp.'
AGENTS_DIR = Path('~/Library/LaunchAgents').expanduser()
LOG_DIR = Path('~/.cache/mcp').expanduser()

log = logging.getLogger('agentkit')


def render_plist(srv: Server, log_dir: Path) -> bytes:
    """Render the launchd plist bytes for a served server."""
    assert srv.serve is not None
    return plistlib.dumps(
        {
            'Label': LABEL_PREFIX + srv.name,
            'ProgramArguments': [srv.command, *srv.args, *srv.serve.args],
            'RunAtLoad': True,
            'KeepAlive': True,
            'ThrottleInterval': 30,
            'StandardOutPath': str(log_dir / f'{srv.name}.log'),
            'StandardErrorPath': str(log_dir / f'{srv.name}.err.log'),
            'EnvironmentVariables': dict(srv.serve.env),
        }
    )


def _launchctl(*args: str) -> bool:
    return subprocess.run(['/bin/launchctl', *args], capture_output=True, check=False).returncode == 0


def _domain() -> str:
    getuid = getattr(os, 'getuid', None)
    return f'gui/{getuid()}' if callable(getuid) else 'gui/0'


def _loaded(lbl: str) -> bool:
    return _launchctl('print', f'{_domain()}/{lbl}')


def _bootstrap(plist: Path) -> None:
    for _ in range(5):
        if _launchctl('bootstrap', _domain(), str(plist)):
            return
        time.sleep(1)
    raise SyncError(f'launchctl bootstrap {plist} failed; see `launchctl print {_domain()}`')


def _write_private(plist: Path, data: bytes) -> None:
    fd = os.open(plist, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(fd, 'wb') as fh:
        fh.write(data)
    if hasattr(os, 'getuid'):
        plist.chmod(0o600)


def sync_serve(
    source: Source,
    record: Record,
    record_path: Path,
    *,
    dry_run: bool,
    agents_dir: Path = AGENTS_DIR,
    log_dir: Path = LOG_DIR,
) -> tuple[bool, Record]:
    """Reconcile launchd LaunchAgents for served MCP servers (macOS only)."""
    if source.platform != 'darwin':
        return False, record
    servers = load_servers(source)
    desired = {LABEL_PREFIX + s.name: render_plist(s, log_dir) for s in servers if s.serve is not None}
    existing = {p.stem: p for p in agents_dir.glob(f'{LABEL_PREFIX}*.plist')} if agents_dir.exists() else {}
    added = tuple(sorted(lbl for lbl in desired if lbl not in existing))
    changed = tuple(
        sorted(
            lbl
            for lbl in desired
            if lbl in existing and (existing[lbl].read_bytes() != desired[lbl] or not _loaded(lbl))
        )
    )
    removed = tuple(sorted(lbl for lbl in existing if lbl not in desired))
    diff = Diff(added, changed, removed)
    log_diff(log, 'launchd', KIND, agents_dir, diff, dry_run=dry_run)
    if dry_run:
        return diff.dirty, record

    if diff.dirty:
        save_record(record_path, record.starting(agents_dir, KIND, sorted(set(desired) | set(removed))))
        for lbl in removed:
            _launchctl('bootout', f'{_domain()}/{lbl}')
            existing[lbl].unlink()
        log_dir.mkdir(parents=True, exist_ok=True)
        agents_dir.mkdir(parents=True, exist_ok=True)
        for lbl in added + changed:
            plist = agents_dir / f'{lbl}.plist'
            _launchctl('bootout', f'{_domain()}/{lbl}')
            _write_private(plist, desired[lbl])
            _bootstrap(plist)
    if diff.dirty or not record.has_seen(agents_dir, KIND):
        record = record.finished(agents_dir, KIND, sorted(desired))
        save_record(record_path, record)
    return diff.dirty, record
