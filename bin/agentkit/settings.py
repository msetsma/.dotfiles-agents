"""Settings: top-level keys merged into a client's JSON settings file."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .errors import CatalogError
from .files import dump_json, read_json, write_atomic
from .ownership import Record, save_record
from .report import Diff, log_diff, warn_commented
from .source import Block, Source


__all__ = ['KIND', 'sync_settings']

KIND = 'settings'
# Other kinds write these keys of the same file.
RESERVED = frozenset({'hooks', 'enabledPlugins', 'extraKnownMarketplaces', 'pluginConfigs'})

log = logging.getLogger('agentkit')


def _load(source: Source) -> list[dict[str, Any]]:
    items = [item for item in source.items(KIND) if source.wants(item)]
    for line in source.unsupported(KIND, KIND, items):
        log.warning('config-sync: warning: %s', line)
    for item in items:
        taken = RESERVED & set(item.get('values', {}))
        if taken:
            raise CatalogError(f'settings {item["name"]}: {", ".join(sorted(taken))} is written by another kind')
    return items


def _desired(client: str, items: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    owners: dict[str, str] = {}
    for item in items:
        if client not in item.get('clients', []):
            continue
        for key, value in item.get('values', {}).items():
            if key in owners:
                raise CatalogError(f'[{client}] settings {owners[key]!r} and {item["name"]!r} both set {key!r}')
            owners[key] = item['name']
            out[key] = value
    return out


def _sync_block(
    block: Block, desired: Mapping[str, Any], record: Record, record_path: Path, *, dry_run: bool
) -> tuple[bool, Record]:
    target = block.path
    jf = read_json(target)
    dropped = record.names(target, KIND) - set(desired)
    diff = Diff(
        added=tuple(sorted(k for k in desired if k not in jf.doc)),
        changed=tuple(sorted(k for k in desired if k in jf.doc and jf.doc[k] != desired[k])),
        removed=tuple(sorted(k for k in dropped if k in jf.doc)),
    )
    log_diff(log, block.client, KIND, target, diff, dry_run=dry_run)
    if jf.commented and diff.dirty:
        warn_commented(log, target, dry_run=dry_run)
    if dry_run or jf.commented:
        return diff.dirty, record

    if diff.dirty:
        save_record(record_path, record.starting(target, KIND, sorted({*desired, *diff.removed})))
        for key in diff.removed:
            del jf.doc[key]
        jf.doc.update(desired)
        write_atomic(target, dump_json(jf.doc), newline=jf.newline)
    if diff.dirty or dropped or set(desired) != record.names(target, KIND) or not record.has_seen(target, KIND):
        record = record.finished(target, KIND, sorted(desired))
        save_record(record_path, record)
    return diff.dirty, record


def sync_settings(source: Source, record: Record, record_path: Path, *, dry_run: bool) -> tuple[bool, Record]:
    """Sync settings keys for every selected client that declares a ``settings`` block."""
    items = _load(source)
    dirty = False
    for block in source.blocks((KIND,)):
        changed, record = _sync_block(block, _desired(block.client, items), record, record_path, dry_run=dry_run)
        dirty |= changed
    return dirty, record
