"""The per-kind switch: which kinds of resource the engine manages on this machine.

Every kind is on unless ``catalog/local.toml`` turns it off::

    [kinds]
    skills = false

With a kind off the engine neither writes nor removes anything of that kind:
the syncer skips it (and so its retirement pass), the service reconciler leaves
every LaunchAgent alone, the unmanaged report leaves it out, and the updater
skips it. That lets another tool take a kind over without the engine, which
treats a missing catalog entry as "remove it", undoing its work.

``KINDS`` is the one list of kinds. A ``Switch`` is built once per run from
``local.toml`` and passed to whatever needs to ask.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .common import die


__all__ = ['ALL_ON', 'KINDS', 'Switch', 'block_kind', 'load_switch', 'off_line', 'report_blocks', 'say_off']

log = logging.getLogger(__name__)

# Kind -> what the engine does for it.
KINDS: Mapping[str, str] = {
    'mcp': 'MCP servers merged into client configs',
    'skills': 'skill links into client skill folders',
    'skillpacks': 'skill packs installed with the skills CLI, here and in agent-update',
    'plugins': 'plugin files linked into a client plugins folder',
    'marketplace': 'Claude Code marketplace plugins',
    'hooks': 'event hooks merged into client hook maps',
    'instructions': 'the managed block in each global instruction file',
    'packages': 'pi packages',
    'serve': 'LaunchAgents for served MCP servers (macOS)',
    'update': 'agent-update: version checks, pin bumps, clones, pulls and builds',
}

# The unmanaged report sorts a skills folder into catalog links and pack copies,
# so it can only read one while both of those kinds are on.
REPORT_NEEDS: Mapping[str, tuple[str, ...]] = {
    'skills': ('skills', 'skillpacks'),
    'skillpacks': ('skills', 'skillpacks'),
}


@dataclass(frozen=True)
class Switch:
    """The kinds turned off on this machine; every other kind is on."""

    off: frozenset[str] = frozenset()

    def is_on(self, kind: str) -> bool:
        if kind not in KINDS:
            raise KeyError(f'{kind!r} is not a kind; see agentsync.kinds.KINDS')
        return kind not in self.off


ALL_ON = Switch()


def load_switch(local: Mapping[str, Any]) -> Switch:
    """The switch ``[kinds]`` in ``catalog/local.toml`` describes; no table means all on."""
    table = local.get('kinds', {})
    if not isinstance(table, Mapping):
        die('catalog/local.toml [kinds] must be a table of <kind> = true or false')
    for kind, on in table.items():
        if kind not in KINDS:
            die(f'catalog/local.toml [kinds]: unknown kind {kind!r}; the kinds are {", ".join(KINDS)}')
        if not isinstance(on, bool):
            die(f'catalog/local.toml [kinds]: {kind} must be true or false, got {on!r}')
    return Switch(off=frozenset(kind for kind, on in table.items() if not on))


def block_kind(block: str, cli: Mapping[str, Any]) -> str | None:
    """The kind a ``[<client>.<block>]`` table in clients.toml belongs to, or None.

    A plugins block is one of two kinds, told apart by its style. A block no
    kind owns (``codex_plugins``, read by the unmanaged report only) is None.
    """
    if block == 'plugins':
        return 'marketplace' if cli.get('style') == 'marketplace' else 'plugins'
    return block if block in KINDS else None


def off_line(scope: str, kind: str) -> str:
    """The one line a run prints in place of a kind's report when it is off."""
    return f'[{scope}] {kind}: off in catalog/local.toml [kinds]; nothing read, written or removed'


def say_off(scope: str, kind: str) -> None:
    """Print that line, so a kind that is off never reads as "no changes"."""
    log.info(off_line(scope, kind))


def _report_needs(block: str, cli: Mapping[str, Any]) -> tuple[str, ...]:
    kind = block_kind(block, cli)
    return REPORT_NEEDS.get(block, (kind,) if kind else ())


def report_blocks(clients: Mapping[str, Mapping[str, Any]], switch: Switch) -> dict[str, dict[str, Any]]:
    """``clients`` without the blocks the unmanaged report must not read."""
    return {
        client: {
            block: cli for block, cli in blocks.items() if all(switch.is_on(kind) for kind in _report_needs(block, cli))
        }
        for client, blocks in clients.items()
    }
