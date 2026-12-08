"""Served MCP servers: one launchd LaunchAgent per catalog server with ``[serve]``.

Each runs once on 127.0.0.1 over streamable HTTP, so agent sessions connect to
it instead of spawning their own stdio copy (``mcp.render`` points clients at
the URL). macOS only. The plist is written 0600 because its env holds the
bearer token. A changed plist is booted out and bootstrapped again; a plist
whose server lost ``[serve]`` or left the catalog is booted out and deleted.
"""

from __future__ import annotations

import os
import plistlib
import subprocess
import time
from pathlib import Path

from .common import CONFIG, die, report


__all__ = ['LABEL_PREFIX', 'label', 'render_plist', 'sync_serve']

LABEL_PREFIX = 'local.mcp.'
AGENTS_DIR = Path('~/Library/LaunchAgents').expanduser()
LOG_DIR = Path('~/.cache/mcp').expanduser()


def label(name: str) -> str:
    return LABEL_PREFIX + name


def render_plist(srv: dict, log_dir: Path) -> bytes:
    name, serve = srv['name'], srv['serve']
    return plistlib.dumps(
        {
            'Label': label(name),
            'ProgramArguments': [srv['command'], *srv['args'], *serve['args']],
            'RunAtLoad': True,
            'KeepAlive': True,
            'ThrottleInterval': 30,
            'StandardOutPath': str(log_dir / f'{name}.log'),
            'StandardErrorPath': str(log_dir / f'{name}.err.log'),
            'EnvironmentVariables': serve['env'],
        }
    )


def _launchctl(*args: str) -> bool:
    return subprocess.run(['/bin/launchctl', *args], capture_output=True, check=False).returncode == 0


def _domain() -> str:
    return f'gui/{os.getuid()}'


def _loaded(lbl: str) -> bool:
    return _launchctl('print', f'{_domain()}/{lbl}')


def _bootstrap(plist: Path) -> None:
    # bootout returns before the service is fully gone; bootstrap can fail (EIO) until it is.
    for _ in range(5):
        if _launchctl('bootstrap', _domain(), str(plist)):
            return
        time.sleep(1)
    die(f'launchctl bootstrap {plist} failed; see `launchctl print {_domain()}`')


def sync_serve(mcp: dict, agents_dir: Path = AGENTS_DIR, log_dir: Path = LOG_DIR) -> bool:
    desired = {label(n): render_plist(s, log_dir) for n, s in mcp.items() if s.get('serve')}
    existing = {p.stem: p for p in agents_dir.glob(f'{LABEL_PREFIX}*.plist')}
    added = sorted(lbl for lbl in desired if lbl not in existing)
    changed = sorted(
        lbl for lbl in desired if lbl in existing and (existing[lbl].read_bytes() != desired[lbl] or not _loaded(lbl))
    )
    removed = sorted(lbl for lbl in existing if lbl not in desired)
    dirty = report('launchd', agents_dir, added, changed, removed, kind='serve')
    if CONFIG.dry_run or not dirty:
        return dirty
    for lbl in removed:
        _launchctl('bootout', f'{_domain()}/{lbl}')
        existing[lbl].unlink()
    log_dir.mkdir(parents=True, exist_ok=True)
    agents_dir.mkdir(parents=True, exist_ok=True)
    for lbl in added + changed:
        plist = agents_dir / f'{lbl}.plist'
        _launchctl('bootout', f'{_domain()}/{lbl}')
        with open(os.open(plist, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'wb') as fh:
            fh.write(desired[lbl])
        plist.chmod(0o600)
        _bootstrap(plist)
    return dirty
