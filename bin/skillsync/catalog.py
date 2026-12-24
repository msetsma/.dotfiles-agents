"""What this machine wants: the skills, rules and packs of the catalog, per client folder.

``agentkit.source`` reads the catalog files and ``catalog/local.toml``; this turns
the kinds skill-sync places into records.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from agentkit.source import Block, Source, load_source

from .errors import CatalogError


__all__ = ['KINDS', 'LINKED', 'Catalog', 'Linked', 'Pack', 'load_catalog']

SKILL_FILE = 'SKILL.md'
# Kind -> the files its folder must hold at least one of.
LINKED = {'skills': SKILL_FILE, 'rules': '*.md'}
KINDS = (*LINKED, 'skillpacks')


@dataclass(frozen=True)
class Linked:
    """One catalog skill or rule set: a folder linked whole into its clients."""

    name: str
    source: Path
    clients: frozenset[str]


@dataclass(frozen=True)
class Pack:
    """One skill pack: a repository and branch whose skills are copied into its clients."""

    name: str
    repo: str
    ref: str
    clients: frozenset[str]


@dataclass(frozen=True)
class Catalog:
    """Everything one run needs, already filtered by the machine's profile."""

    root: Path
    blocks: tuple[Block, ...]
    linked: Mapping[str, tuple[Linked, ...]]
    packs: tuple[Pack, ...]

    def linked_for(self, kind: str, client: str) -> tuple[Linked, ...]:
        return tuple(item for item in self.linked[kind] if client in item.clients)

    def packs_for(self, client: str) -> tuple[Pack, ...]:
        return tuple(p for p in self.packs if client in p.clients)


def _linked(source: Source, kind: str) -> tuple[Linked, ...]:
    root, dropped = source.root / kind, frozenset(source.retired(kind))
    items = source.items(kind)
    for item in items:
        if not any((root / item['name']).glob(LINKED[kind])):
            raise CatalogError(f'{kind} {item["name"]}: missing {root / item["name"] / LINKED[kind]}')
    keep = [i for i in items if source.wants(i) and i['name'] not in dropped]
    return tuple(Linked(i['name'], root / i['name'], frozenset(i.get('clients', []))) for i in keep)


def _packs(source: Source) -> tuple[Pack, ...]:
    items = [i for i in source.items('skillpacks') if source.wants(i)]
    for item in items:
        if not isinstance(item.get('repo'), str) or not isinstance(item.get('ref'), str):
            raise CatalogError(f'skill pack {item["name"]}: needs a repo and a ref')
    return tuple(Pack(i['name'], i['repo'], i['ref'], frozenset(i.get('clients', []))) for i in items)


def load_catalog(catalog: Path) -> Catalog:
    """The catalog under ``catalog``, filtered by its ``local.toml``."""
    source = load_source(catalog, sys.platform)
    return Catalog(
        root=catalog,
        blocks=source.blocks(KINDS),
        linked={kind: _linked(source, kind) for kind in LINKED},
        packs=_packs(source),
    )
