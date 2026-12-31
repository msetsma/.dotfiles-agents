#!/usr/bin/env python3
"""config-sync - materialise client-config kinds of the agent catalog.

Usage
-----
  config-sync                       apply all implemented kinds
  config-sync --dry-run             show changes, write nothing
  config-sync --kind instructions   limit to one or more kinds
  config-sync --restart-serve       restart the served MCP servers (Windows)
  config-sync --within DIR          refuse unless every path used is under DIR
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path


# Sibling package, importable even when the script dir is not on sys.path (-P).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from agentkit.errors import SyncError
from agentkit.hooks import sync_hooks
from agentkit.instructions import sync_instructions
from agentkit.marketplace import sync_marketplace
from agentkit.mcp import sync_mcp
from agentkit.one_run import one_run
from agentkit.ownership import Record, load_record
from agentkit.serve import sync_serve
from agentkit.serve_windows import sync_serve_windows
from agentkit.settings import sync_settings
from agentkit.source import Source, load_source


__all__ = ['HANDLERS', 'KINDS', 'Places', 'main', 'run']

type Handler = Callable[[Source, Record, Path, bool], tuple[bool, Record]]


def _run_serve(source: Source, record: Record, record_path: Path, dry_run: bool) -> tuple[bool, Record]:
    if source.platform == 'win32':
        return sync_serve_windows(source, record, record_path, dry_run=dry_run)
    return sync_serve(source, record, record_path, dry_run=dry_run)


def _run_instructions(source: Source, record: Record, record_path: Path, dry_run: bool) -> tuple[bool, Record]:
    return sync_instructions(source, record, record_path, dry_run=dry_run)


def _run_mcp(source: Source, record: Record, record_path: Path, dry_run: bool) -> tuple[bool, Record]:
    return sync_mcp(source, record, record_path, dry_run=dry_run)


def _run_hooks(source: Source, record: Record, record_path: Path, dry_run: bool) -> tuple[bool, Record]:
    return sync_hooks(source, record, record_path, dry_run=dry_run)


def _run_marketplace(source: Source, record: Record, record_path: Path, dry_run: bool) -> tuple[bool, Record]:
    return sync_marketplace(source, record, record_path, dry_run=dry_run)


def _run_settings(source: Source, record: Record, record_path: Path, dry_run: bool) -> tuple[bool, Record]:
    return sync_settings(source, record, record_path, dry_run=dry_run)


HANDLERS: dict[str, Handler] = {
    'serve': _run_serve,
    'instructions': _run_instructions,
    'mcp': _run_mcp,
    'hooks': _run_hooks,
    'settings': _run_settings,
    'marketplace': _run_marketplace,
}
KINDS: tuple[str, ...] = tuple(HANDLERS)

log = logging.getLogger('agentkit')


@dataclass(frozen=True)
class Places:
    """The catalog folder and state folder a run reads and writes."""

    catalog: Path
    state: Path
    platform: str = sys.platform

    @property
    def record(self) -> Path:
        return self.state / 'config-owned.json'

    @classmethod
    def default(cls) -> Places:
        xdg = os.environ.get('XDG_STATE_HOME')
        state = Path(xdg) if xdg else Path.home() / '.local' / 'state'
        return cls(Path(__file__).resolve().parent.parent / 'catalog', state / 'dotfiles-agents')


def _check_within(root: Path, source: Source, places: Places, kinds: Sequence[str]) -> None:
    block_kinds = tuple('plugins' if k == 'marketplace' else k for k in kinds)
    used = [places.state, *(block.path for block in source.blocks(block_kinds))]
    outside = [str(path) for path in used if not path.resolve().is_relative_to(root.resolve())]
    if outside:
        raise SyncError(f'--within {root}: these are outside it: {", ".join(outside)}')


def run(places: Places, *, dry_run: bool, kinds: Sequence[str] | None = None, within: Path | None = None) -> bool:
    """Run the selected kinds; return True when anything changed or would change."""
    selected = tuple(kinds) if kinds else KINDS
    unknown = [kind for kind in selected if kind not in HANDLERS]
    if unknown:
        raise SyncError(f'unknown kind(s): {", ".join(unknown)}')
    source = load_source(places.catalog, places.platform)
    if within is not None:
        _check_within(within, source, places, selected)
    with nullcontext() if dry_run else one_run(places.state):
        record = load_record(places.record)
        if record.pending:
            log.info('config-sync: the last run was interrupted; finishing it')
        dirty = False
        for kind in selected:
            changed, record = HANDLERS[kind](source, record, places.record, dry_run)
            dirty |= changed
    return dirty


def restart_served(places: Places) -> None:
    """Restart every served server on Windows, first updating what each one runs from."""
    if places.platform != 'win32':
        raise SyncError('--restart-serve is for Windows; on macOS use `mise run serve:restart`')
    source = load_source(places.catalog, places.platform)
    with one_run(places.state):
        sync_serve_windows(source, load_record(places.record), places.record, dry_run=False, restart=True)


def _guarded(args: argparse.Namespace) -> tuple[str, bool]:
    try:
        if args.restart_serve:
            restart_served(Places.default())
            return '', True
        return '', run(Places.default(), dry_run=args.dry_run, kinds=args.kind, within=args.within)
    except SyncError as exc:
        return str(exc), False


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Materialise client-config kinds of the agent catalog.')
    ap.add_argument('--dry-run', action='store_true', help='show changes, write nothing')
    ap.add_argument('--kind', action='append', choices=KINDS, help='limit to a kind (repeatable)')
    ap.add_argument('--restart-serve', action='store_true', help='Windows: restart every served MCP server')
    ap.add_argument('--within', type=Path, help='refuse to run unless every path used is under this one')
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(message)s', stream=sys.stdout)
    failure, dirty = _guarded(args)
    if failure:
        log.error('config-sync: error: %s', failure)
        return 1
    log.info('')
    log.info('dry-run complete - nothing written' if args.dry_run else 'done' if dirty else 'already in sync')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
