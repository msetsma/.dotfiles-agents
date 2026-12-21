#!/usr/bin/env python3
"""agent-sync - materialise the agent catalog into every client's config.

Single source of truth
----------------------
  catalog/mcp/*.toml   one file per MCP server (custom + third-party); a
                       [serve] block runs it once as a launchd LaunchAgent on
                       127.0.0.1 and points clients at its URL (bin/agentsync/serve.py)
  catalog/skills/*.toml    one file per skill (content in catalog/skills/<name>/)
  catalog/plugins/*.toml   one file per plugin (content in catalog/plugins/<name>.ts)
  catalog/hooks/*.toml     one file per event hook
  catalog/instructions/*.toml  one file per instruction overlay (content in <name>.md)
  catalog/packages/*.toml  one file per pi package (npm / git / local source)
  catalog/skillpacks/*.toml  one file per skill pack (a GitHub repo of skills)
  catalog/clients.toml     where each agent keeps each kind, and how it spells it
  catalog/paths.toml       machine-specific command paths + variables
  catalog/retired.toml     resources to scrub from every client
  catalog/external.toml    items other apps own, left out of the unmanaged report
  catalog/local.toml       untracked per-machine overrides + [profile] selection
                           (see bin/agent_profile.py) + the [kinds] switch
                           (see bin/agentsync/kinds.py)

Behaviour
---------
Each client declares one block per *kind* it supports. Three strategies:

* ``merge``     rewrite a subtree of a shared config in place, leaving every
                other key alone (MCP maps; hook event maps; pi package list).
* ``symlink``   link each catalog item into a client directory (skills, plugins).
* ``block``     swap a marked region inside a shared markdown file, leaving the
                rest of the file alone (instructions).

The engine lives in ``bin/agentsync/``, one module per resource kind (catalog
loading, mcp, skills, skillpacks, plugins, marketplace, hooks, instructions, packages) over
shared helpers in ``common``. This script is the entry point: it loads the
catalog and runs each client's syncers.

A dry run also lists what is installed in a client but not in the catalog
(``agentsync/unmanaged.py``); a real sync prints only how many there are.

Usage
-----
  agent-sync                apply changes
  agent-sync --dry-run      semantic diff, write nothing
  agent-sync --client codex limit to one client
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable
from pathlib import Path


# Sibling modules, importable even when the script dir is not on sys.path (-P).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from agent_profile import deep_merge, select_clients
from agentsync import common
from agentsync.catalog import load_catalogs, load_retired
from agentsync.common import CONFIG, attach_console, build_context, die, load_local, load_toml, warn
from agentsync.hooks import sync_hooks
from agentsync.instructions import sync_instructions
from agentsync.kinds import ALL_ON, Switch, block_kind, load_switch, report_blocks, say_off
from agentsync.mcp import MCP_SYNCERS, mcp_client_kind, render
from agentsync.packages import sync_packages
from agentsync.plugins import sync_plugins
from agentsync.serve import sync_serve
from agentsync.skillpacks import sync_skillpacks
from agentsync.skills import sync_skills
from agentsync.unmanaged import Found, find_unmanaged, load_allowed


__all__ = ['main', 'sync_client', 'sync_served', 'warn_unsupported']

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def _sync_mcp(client: str, cli: dict, catalogs: dict, retired: dict) -> bool:
    desired = {n: render(s, cli, client) for n, s in catalogs['mcp'].items() if client in s['clients']}
    return MCP_SYNCERS[mcp_client_kind(cli)](client, cli, desired, retired['mcp'])


type BlockSyncer = Callable[[str, dict, dict, dict], bool]

# One syncer per client block, in the order a client's blocks are synced.
BLOCK_SYNCERS: dict[str, BlockSyncer] = {
    'mcp': _sync_mcp,
    'skills': lambda client, cli, cat, ret: sync_skills(client, cli, cat['skills'], ret['skills']),
    'skillpacks': lambda client, cli, cat, _ret: sync_skillpacks(client, cli, cat['skillpacks']),
    'plugins': lambda client, cli, cat, ret: sync_plugins(client, cli, cat['plugins'], ret['plugins']),
    'hooks': lambda client, cli, cat, ret: sync_hooks(client, cli, cat['hooks'], ret['hook_commands']),
    'packages': lambda client, cli, cat, ret: sync_packages(client, cli, cat['packages'], ret['packages']),
    'instructions': lambda client, cli, cat, ret: sync_instructions(
        client, cli, cat['instructions'], ret['instructions']
    ),
}


def sync_client(client: str, blocks: dict, catalogs: dict, retired: dict, switch: Switch = ALL_ON) -> bool:
    """Sync each block the client declares, except those whose kind is off.

    Retirement happens inside each syncer, so a kind that is off retires nothing.
    """
    dirty = False
    for block, syncer in BLOCK_SYNCERS.items():
        if block not in blocks:
            continue
        kind = block_kind(block, blocks[block])
        if kind is not None and not switch.is_on(kind):
            say_off(client, kind)
            continue
        dirty |= syncer(client, blocks[block], catalogs, retired)
    return dirty


def sync_served(
    mcp: dict, switch: Switch, *, platform: str = sys.platform, reconcile: Callable[[dict], bool] | None = None
) -> bool:
    """Reconcile the LaunchAgents of served servers: macOS only, and only while ``serve`` is on."""
    if platform != 'darwin':
        return False
    if not switch.is_on('serve'):
        say_off('launchd', 'serve')
        return False
    return (reconcile or sync_serve)(mcp)


def warn_unsupported(clients: dict, catalogs: dict, selected: list[str]) -> None:
    """Warn when a catalog item names a selected client lacking that kind's block.

    ``sync_client`` only syncs the kinds a client declares, so such an item would
    otherwise be skipped without a word.
    """
    for kind, items in catalogs.items():
        for name, item in sorted(items.items()):
            for client in item['clients']:
                if client in selected and kind not in clients.get(client, {}):
                    warn(f'{kind} {name!r} lists {client}, which has no [{client}.{kind}] block; skipped')


def report_unmanaged(found: list[Found]) -> None:
    """The full list on a dry run; after a real sync, only a count."""
    if not found:
        return
    if not CONFIG.dry_run:
        log.info('%d unmanaged item(s); `make agent-check` lists them', len(found))
        return
    log.info('')
    log.info('not in the catalog (add it, retire it, or allow it in catalog/external.toml):')
    for item in found:
        log.info('  ? [%s] %s: %s', item.client, item.kind, item.name)


def main() -> int:
    ap = argparse.ArgumentParser(description='Sync the agent catalog into client configs.')
    ap.add_argument('--dry-run', action='store_true', help='show changes, write nothing')
    ap.add_argument('--client', action='append', help='limit to a client (repeatable)')
    args = ap.parse_args()
    attach_console(log)
    CONFIG.dry_run = args.dry_run

    local = load_local()
    switch = load_switch(local)
    profile = local.get('profile', {})
    ctx = build_context(local)
    catalogs = load_catalogs(ctx, local, profile)
    clients = deep_merge(load_toml(common.CATALOG / 'clients.toml'), local.get('clients', {}))
    retired = load_retired(common.CATALOG / 'retired.toml', ctx)
    allowed = load_allowed(local)

    wanted = profile.get('clients')
    requested = args.client or (wanted if isinstance(wanted, list) else [])
    selected = args.client or select_clients(clients, profile)
    unknown = [c for c in requested if c not in clients]
    if unknown:
        die(f'unknown client(s): {", ".join(unknown)}')

    warn_unsupported(clients, catalogs, selected)
    # Served servers first, so clients pointed at a URL find it listening.
    dirty_any = sync_served(catalogs['mcp'], switch)
    for client in selected:
        dirty_any |= sync_client(client, clients[client], catalogs, retired, switch)
    reported = report_blocks({c: clients[c] for c in selected}, switch)
    report_unmanaged(find_unmanaged(reported, catalogs, retired, allowed))

    log.info('')
    if CONFIG.dry_run:
        log.info('dry-run complete - nothing written')
    else:
        log.info('done' if dirty_any else 'already in sync')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
