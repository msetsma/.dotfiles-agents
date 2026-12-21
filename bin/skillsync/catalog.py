"""What this machine wants: the skills and packs of the catalog, per client folder.

``agentkit.source`` reads the catalog files and ``catalog/local.toml``; this turns
the two kinds skill-sync places into records.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from agentkit.source import Block, Source, load_source

from .errors import CatalogError


__all__ = ['KINDS', 'Catalog', 'Pack', 'Skill', 'load_catalog']

KINDS = ('skills', 'skillpacks')
SKILL_FILE = 'SKILL.md'


@dataclass(frozen=True)
class Skill:
    """One catalog skill: a folder holding SKILL.md, linked into its clients."""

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

    skills_root: Path
    blocks: tuple[Block, ...]
    skills: tuple[Skill, ...]
    packs: tuple[Pack, ...]
    engine_owns: frozenset[str]

    def skills_for(self, client: str) -> tuple[Skill, ...]:
        return tuple(s for s in self.skills if client in s.clients)

    def packs_for(self, client: str) -> tuple[Pack, ...]:
        return tuple(p for p in self.packs if client in p.clients)


def _skills(source: Source, dropped: frozenset[str]) -> tuple[Skill, ...]:
    root = source.root / 'skills'
    items = source.items('skills')
    for item in items:
        if not (root / item['name'] / SKILL_FILE).is_file():
            raise CatalogError(f'skill {item["name"]}: missing {root / item["name"] / SKILL_FILE}')
    keep = [i for i in items if source.wants(i) and i['name'] not in dropped]
    return tuple(Skill(i['name'], root / i['name'], frozenset(i.get('clients', []))) for i in keep)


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
        skills_root=catalog / 'skills',
        blocks=source.blocks(KINDS),
        skills=_skills(source, frozenset(source.retired('skills'))),
        packs=_packs(source),
        engine_owns=source.engine_owns(KINDS),
    )
