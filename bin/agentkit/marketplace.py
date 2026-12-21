"""Claude Code marketplace plugins: enabledPlugins, extraKnownMarketplaces and pluginConfigs."""

from __future__ import annotations

import logging
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import CatalogError
from .files import dump_json, read_json, write_atomic
from .ownership import Record, save_record
from .report import Diff, log_diff, warn_commented
from .source import Block, Source


__all__ = ['KIND', 'sync_marketplace']

KIND = 'marketplace'

log = logging.getLogger('agentkit')


@dataclass(frozen=True)
class MarketplacePlugin:
    """One Claude Code marketplace plugin from ``catalog/plugins/*.toml``."""

    name: str
    plugin_id: str
    clients: frozenset[str]
    marketplace: Mapping[str, Any]
    order: int | None
    options: Mapping[str, Any] | None


def _market_of(plugin_id: str) -> str:
    return plugin_id.partition('@')[2]


def _marketplace_arg(source: Mapping[str, Any]) -> str:
    if source['source'] == 'github':
        return str(source['repo'])
    if source['source'] == 'git':
        return str(source['url'])
    return str(source['path'])


def _default_cli(command: Sequence[str], args: Sequence[str]) -> None:
    exe = shutil.which(command[0])
    if not exe:
        log.info('  %s not on PATH; run `%s`', command[0], ' '.join([*command, *args]))
        return
    subprocess.run([exe, *command[1:], *args], check=False)


def _load(source: Source) -> tuple[MarketplacePlugin, ...]:
    retired = frozenset(source.retired('plugins'))
    raws = [item for item in source.items('plugins') if source.wants(item)]
    for line in source.unsupported('plugins', 'plugins', raws):
        log.warning('config-sync: warning: %s', line)
    out: list[MarketplacePlugin] = []
    for raw in raws:
        if 'marketplace' not in raw or raw['name'] in retired:
            continue
        order = raw.get('order')
        if order is not None and (not isinstance(order, int) or isinstance(order, bool)):
            raise CatalogError(f'plugin {raw["name"]}: order must be an integer, got {order!r}')
        out.append(
            MarketplacePlugin(
                name=raw['name'],
                plugin_id=raw['plugin'],
                clients=frozenset(raw.get('clients', [])),
                marketplace=source.context.expand(raw['marketplace']),
                order=order,
                options=dict(raw['options']) if 'options' in raw else None,
            )
        )
    return tuple(out)


def _load_order(desired: Mapping[str, MarketplacePlugin], enabled: Mapping[str, Any]) -> list[str]:
    ranked = sorted((p for p in desired.values() if p.order is not None), key=lambda p: (p.order or 0, p.name))
    ranked_ids = [p.plugin_id for p in ranked]
    kept = [i for i in enabled if i not in ranked_ids]
    new = sorted((i for i in desired if i not in enabled and i not in ranked_ids), key=lambda i: desired[i].name)
    return ranked_ids + kept + new


def _order_drift(enabled: Mapping[str, Any], desired: Mapping[str, MarketplacePlugin]) -> bool:
    return list(enabled) != [i for i in _load_order(desired, enabled) if i in enabled]


def _options_drift(configs: Mapping[str, Any], plugin_id: str, plugin: MarketplacePlugin) -> bool:
    return configs.get(plugin_id, {}).get('options') != plugin.options


def _want_config(current: Mapping[str, Any], plugin: MarketplacePlugin) -> dict[str, Any]:
    rest = {k: v for k, v in current.items() if k != 'options'}
    return rest | {'options': dict(plugin.options)} if plugin.options is not None else rest


def _merge_configs(
    configs: Mapping[str, Any], desired: Mapping[str, MarketplacePlugin], removed: Sequence[str]
) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for plugin_id, current in configs.items():
        if plugin_id in removed:
            continue
        config = _want_config(current, desired[plugin_id]) if plugin_id in desired else current
        if config:
            merged[plugin_id] = config
    for plugin_id, plugin in desired.items():
        if plugin_id not in merged and plugin.options is not None:
            merged[plugin_id] = {'options': dict(plugin.options)}
    return merged


def _orphan_markets(enabled: Mapping[str, Any], removed: Sequence[str], want_markets: Mapping[str, Any]) -> list[str]:
    still_used = {_market_of(i) for i in enabled if i not in removed} | set(want_markets)
    return sorted({_market_of(i) for i in removed} - still_used)


def _diff_plugins(
    doc: Mapping[str, Any], desired: Mapping[str, MarketplacePlugin], retired: frozenset[str], owned_ids: frozenset[str]
) -> tuple[dict[str, Any], Diff]:
    enabled: Mapping[str, Any] = doc.get('enabledPlugins', {})
    markets: Mapping[str, Any] = doc.get('extraKnownMarketplaces', {})
    configs: Mapping[str, Any] = doc.get('pluginConfigs', {})
    want_markets = {_market_of(i): {'source': dict(p.marketplace)} for i, p in desired.items()}
    added = sorted(i for i in desired if enabled.get(i) is not True)
    changed = sorted(
        i
        for i, p in desired.items()
        if i not in added
        and (markets.get(_market_of(i)) != want_markets[_market_of(i)] or _options_drift(configs, i, p))
    )
    removed = sorted(i for i in enabled if i not in desired and (i.partition('@')[0] in retired or i in owned_ids))
    if _order_drift(enabled, desired):
        changed.append('enabledPlugins order')
    return want_markets, Diff(tuple(added), tuple(changed), tuple(removed))


def _reconcile_cli(
    command: Sequence[str],
    desired: Mapping[str, MarketplacePlugin],
    markets: Mapping[str, Any],
    diff: Diff,
    orphans: Sequence[str],
) -> None:
    for plugin_id in diff.removed:
        _default_cli(command, ['uninstall', plugin_id])
    for name in orphans:
        _default_cli(command, ['marketplace', 'remove', name])
    for plugin_id in diff.added:
        if _market_of(plugin_id) not in markets:
            _default_cli(command, ['marketplace', 'add', _marketplace_arg(desired[plugin_id].marketplace)])
        _default_cli(command, ['install', plugin_id])


def _sync_block(
    block: Block,
    plugins: tuple[MarketplacePlugin, ...],
    retired: frozenset[str],
    record: Record,
    record_path: Path,
    *,
    dry_run: bool,
) -> tuple[bool, Record]:
    target = block.path
    jf = read_json(target)
    desired = {p.plugin_id: p for p in plugins if block.client in p.clients}
    want_markets, diff = _diff_plugins(jf.doc, desired, retired, record.names(target, KIND))
    log_diff(log, block.client, 'plugins', target, diff, dry_run=dry_run)
    if jf.commented:
        if diff.dirty:
            warn_commented(log, target, dry_run=dry_run)
        return diff.dirty, record
    if dry_run:
        return diff.dirty, record

    if diff.dirty:
        save_record(record_path, record.starting(target, KIND, sorted(set(desired) | set(diff.removed))))
        enabled: dict[str, Any] = jf.doc.get('enabledPlugins', {})
        markets: dict[str, Any] = jf.doc.get('extraKnownMarketplaces', {})
        configs: dict[str, Any] = jf.doc.get('pluginConfigs', {})
        orphans = _orphan_markets(enabled, diff.removed, want_markets)
        jf.doc['enabledPlugins'] = {
            i: True if i in desired else enabled[i] for i in _load_order(desired, enabled) if i not in diff.removed
        }
        jf.doc['extraKnownMarketplaces'] = {m: s for m, s in markets.items() if m not in orphans} | want_markets
        merged_configs = _merge_configs(configs, desired, diff.removed)
        if merged_configs or 'pluginConfigs' in jf.doc:
            jf.doc['pluginConfigs'] = merged_configs
        write_atomic(target, dump_json(jf.doc), newline=jf.newline)
        _reconcile_cli(block.table['command'], desired, markets, diff, orphans)
    if diff.dirty or not record.has_seen(target, KIND):
        record = record.finished(target, KIND, sorted(desired))
        save_record(record_path, record)
    return diff.dirty, record


def sync_marketplace(source: Source, record: Record, record_path: Path, *, dry_run: bool) -> tuple[bool, Record]:
    """Sync Claude Code marketplace plugins for every selected client that declares them."""
    plugins = _load(source)
    retired = frozenset(source.retired('plugins'))
    dirty = False
    for block in source.blocks(('plugins',)):
        if block.table.get('style') != 'marketplace':
            continue
        changed, record = _sync_block(block, plugins, retired, record, record_path, dry_run=dry_run)
        dirty |= changed
    return dirty, record
