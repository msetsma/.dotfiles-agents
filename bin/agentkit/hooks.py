"""Event hooks: per-client rendering and additive merge into a shared event map."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import CatalogError
from .files import dump_json, read_json, write_atomic
from .ownership import Record, save_record
from .report import Diff, log_diff, warn_commented
from .source import Block, Source


__all__ = ['KIND', 'sync_hooks']

KIND = 'hooks'
type HookKey = tuple[str, str]
type Renderer = Callable[[Hook], dict[str, Any]]

log = logging.getLogger('agentkit')


@dataclass(frozen=True)
class Hook:
    """One catalog hook definition from ``catalog/hooks/*.toml``."""

    name: str
    event: str
    matcher: str
    clients: frozenset[str]
    command: str
    timeout: int | None
    status_message: str | None


def _render_claude_code(hook: Hook) -> dict[str, Any]:
    cmd: dict[str, Any] = {'type': 'command', 'command': hook.command}
    if hook.timeout is not None:
        cmd['timeout'] = hook.timeout
    if hook.status_message:
        cmd['statusMessage'] = hook.status_message
    return {'matcher': hook.matcher, 'hooks': [cmd]}


def _render_codex(hook: Hook) -> dict[str, Any]:
    cmd: dict[str, Any] = {'type': 'command', 'command': hook.command}
    if hook.timeout is not None:
        cmd['timeout'] = hook.timeout
    return {'matcher': hook.matcher, 'hooks': [cmd]}


RENDERERS: Mapping[str, Renderer] = {'claude-code': _render_claude_code, 'codex': _render_codex}


def _load(source: Source) -> tuple[Hook, ...]:
    raws = [item for item in source.items(KIND) if source.wants(item)]
    for line in source.unsupported(KIND, KIND, raws):
        log.warning('config-sync: warning: %s', line)
    out: list[Hook] = []
    for raw in raws:
        cmd = raw['command']
        out.append(
            Hook(
                name=raw['name'],
                event=raw['event'],
                matcher=raw.get('matcher', ''),
                clients=frozenset(raw.get('clients', [])),
                command=source.context.expand(cmd['run']),
                timeout=cmd.get('timeout'),
                status_message=cmd.get('statusMessage'),
            )
        )
    return tuple(out)


def _record_key(key: HookKey) -> str:
    return f'{key[0]}\t{key[1]}'


def _group_commands(group: Mapping[str, Any]) -> list[str]:
    return [entry.get('command', '') for entry in group.get('hooks', [])]


def _collect_desired(client: str, hooks: tuple[Hook, ...], renderer: Renderer) -> dict[HookKey, dict[str, Any]]:
    groups: dict[HookKey, dict[str, Any]] = {}
    owners: dict[HookKey, str] = {}
    for hook in hooks:
        if client not in hook.clients:
            continue
        key = (hook.event, hook.command)
        if key in owners:
            raise CatalogError(
                f'[{client}] hooks {owners[key]!r} and {hook.name!r} share event {key[0]!r} and command {key[1]!r}'
            )
        owners[key] = hook.name
        groups[key] = renderer(hook)
    return groups


def _delisted_groups(client: str, hooks: tuple[Hook, ...], renderer: Renderer) -> dict[HookKey, list[dict[str, Any]]]:
    out: dict[HookKey, list[dict[str, Any]]] = {}
    for hook in hooks:
        if client not in hook.clients:
            out.setdefault((hook.event, hook.command), []).append(renderer(hook))
    return out


def _owned_command(
    event: str,
    group: Mapping[str, Any],
    owned_cmds: frozenset[str],
    delisted: Mapping[HookKey, list[dict[str, Any]]],
    recorded: frozenset[str],
) -> str | None:
    commands = _group_commands(group)
    if len(commands) != 1:
        return None
    command = commands[0]
    if (
        command in owned_cmds
        or group in delisted.get((event, command), [])
        or _record_key((event, command)) in recorded
    ):
        return command
    return None


def _split_hooks(
    container: Mapping[str, list[dict[str, Any]]],
    owned_cmds: frozenset[str],
    delisted: Mapping[HookKey, list[dict[str, Any]]],
    recorded: frozenset[str],
    retired: frozenset[str],
) -> tuple[dict[str, list[dict[str, Any]]], dict[HookKey, list[dict[str, Any]]], list[str]]:
    kept: dict[str, list[dict[str, Any]]] = {}
    managed: dict[HookKey, list[dict[str, Any]]] = {}
    retired_labels: list[str] = []
    for event, groups in container.items():
        for group in groups:
            command = _owned_command(event, group, owned_cmds, delisted, recorded)
            if command is not None:
                managed.setdefault((event, command), []).append(group)
            elif any(c in retired for c in _group_commands(group)):
                retired_labels.append(f'retired @ {event}')
            else:
                kept.setdefault(event, []).append(group)
    return kept, managed, retired_labels


def _deep_get(doc: dict[str, Any], keys: list[str]) -> dict[str, Any]:
    node = doc
    for key in keys:
        node = node.setdefault(key, {})
    return node


def _sync_block(
    block: Block, hooks: tuple[Hook, ...], retired: frozenset[str], record: Record, record_path: Path, *, dry_run: bool
) -> tuple[bool, Record]:
    style = block.table['style']
    if style not in RENDERERS:
        log.info('[%s] hooks: style %r not supported yet; skipping', block.client, style)
        return False, record
    target = block.path
    renderer = RENDERERS[style]
    desired = _collect_desired(block.client, hooks, renderer)
    names = {(h.event, h.command): h.name for h in hooks}
    owned_cmds = frozenset(h.command for h in hooks if block.client in h.clients)
    delisted = _delisted_groups(block.client, hooks, renderer)
    recorded = record.names(target, KIND)

    jf = read_json(target)
    container = _deep_get(jf.doc, block.table['container'])
    kept, managed, retired_labels = _split_hooks(container, owned_cmds, delisted, recorded, retired)

    def label(key: HookKey) -> str:
        return f'{names.get(key, key[1])} @ {key[0]}'

    diff = Diff(
        added=tuple(sorted(label(k) for k in desired if k not in managed)),
        changed=tuple(sorted(label(k) for k in desired if k in managed and managed[k] != [desired[k]])),
        removed=tuple(sorted([label(k) for k in managed if k not in desired] + retired_labels)),
    )
    log_diff(log, block.client, KIND, target, diff, dry_run=dry_run)
    if jf.commented:
        if diff.dirty:
            warn_commented(log, target, dry_run=dry_run)
        return diff.dirty, record
    if dry_run:
        return diff.dirty, record

    owned_keys = sorted(_record_key(k) for k in desired)
    if diff.dirty:
        touched = sorted({_record_key(k) for k in desired} | {_record_key(k) for k in managed})
        save_record(record_path, record.starting(target, KIND, touched))
        merged = {event: list(groups) for event, groups in kept.items()}
        for (event, _command), group in desired.items():
            merged.setdefault(event, []).append(group)
        container.clear()
        container.update(merged)
        write_atomic(target, dump_json(jf.doc), newline=jf.newline)
    if diff.dirty or not record.has_seen(target, KIND):
        record = record.finished(target, KIND, owned_keys)
        save_record(record_path, record)
    return diff.dirty, record


def sync_hooks(source: Source, record: Record, record_path: Path, *, dry_run: bool) -> tuple[bool, Record]:
    """Sync event hooks for every selected client that declares a ``hooks`` block."""
    hooks = _load(source)
    retired = frozenset(source.retired('hook_commands'))
    dirty = False
    for block in source.blocks((KIND,)):
        changed, record = _sync_block(block, hooks, retired, record, record_path, dry_run=dry_run)
        dirty |= changed
    return dirty, record
