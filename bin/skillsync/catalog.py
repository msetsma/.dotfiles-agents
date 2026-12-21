"""What this machine wants: the skills and packs of the catalog, per client folder.

Reads the same files the old engine reads (``catalog/skills``, ``catalog/skillpacks``,
``clients.toml``, ``retired.toml`` and the untracked ``local.toml`` with its
``[profile]``, ``[clients]``, ``[skills]``, ``[skillpacks]`` and ``[kinds]`` tables)
and imports nothing from the engine, so it stays when the engine goes.
"""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import CatalogError


__all__ = ['KINDS', 'Block', 'Catalog', 'Pack', 'Skill', 'load_catalog']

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
class Block:
    """One ``[<client>.<kind>]`` table of a selected client: the folder that kind goes to."""

    client: str
    kind: str
    base: Path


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


def _toml(path: Path) -> dict[str, Any]:
    try:
        with open(path, 'rb') as fh:
            return tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise CatalogError(f'{path}: cannot read: {exc}') from exc


def _merged(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """``override`` laid over ``base``, tables merged key by key."""
    both = {k for k in override if isinstance(base.get(k), Mapping) and isinstance(override[k], Mapping)}
    return {**base, **override, **{k: _merged(base[k], override[k]) for k in both}}


def _selected(item: Mapping[str, Any], profile: Mapping[str, Any]) -> bool:
    excluded = item['name'] in profile.get('exclude', [])
    return not excluded and not set(item.get('tags', [])) & set(profile.get('exclude_tags', []))


def _clients(clients: Mapping[str, Any], profile: Mapping[str, Any]) -> list[str]:
    """The clients this machine syncs: the profile's list, ``"auto"``, or all of them."""
    wanted = profile.get('clients')
    if wanted is None:
        return list(clients)
    if wanted != 'auto':
        return [name for name in clients if name in wanted]
    paths = {c: [Path(b['path']).expanduser() for b in blocks.values() if 'path' in b] for c, blocks in clients.items()}
    return [client for client, found in paths.items() if any(p.parent.exists() for p in found)]


def _items(folder: Path, kind: str, local: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Each ``<folder>/*.toml`` with its ``local.toml [<kind>.<name>]`` override merged in."""
    raws = [(path, _toml(path)) for path in sorted(folder.glob('*.toml'))]
    missing = [path.name for path, raw in raws if 'name' not in raw]
    if missing:
        raise CatalogError(f'{folder}: no name in {", ".join(missing)}')
    return [_merged(raw, local.get(kind, {}).get(raw['name'], {})) for _, raw in raws]


def _skills(root: Path, local: Mapping[str, Any], dropped: frozenset[str]) -> tuple[Skill, ...]:
    profile = local.get('profile', {})
    items = _items(root, 'skills', local)
    for item in items:
        if not (root / item['name'] / SKILL_FILE).is_file():
            raise CatalogError(f'skill {item["name"]}: missing {root / item["name"] / SKILL_FILE}')
    keep = [i for i in items if _selected(i, profile) and i['name'] not in dropped]
    return tuple(Skill(i['name'], root / i['name'], frozenset(i.get('clients', []))) for i in keep)


def _packs(folder: Path, local: Mapping[str, Any]) -> tuple[Pack, ...]:
    items = [i for i in _items(folder, 'skillpacks', local) if _selected(i, local.get('profile', {}))]
    for item in items:
        if not isinstance(item.get('repo'), str) or not isinstance(item.get('ref'), str):
            raise CatalogError(f'skill pack {item["name"]}: needs a repo and a ref')
    return tuple(Pack(i['name'], i['repo'], i['ref'], frozenset(i.get('clients', []))) for i in items)


def _engine_owns(local: Mapping[str, Any]) -> frozenset[str]:
    """The kinds the old engine still manages: every kind ``[kinds]`` does not turn off."""
    table = local.get('kinds', {})
    if not isinstance(table, Mapping):
        raise CatalogError('catalog/local.toml [kinds] must be a table')
    return frozenset(kind for kind in KINDS if table.get(kind, True) is not False)


def load_catalog(catalog: Path) -> Catalog:
    """The catalog under ``catalog``, filtered by its ``local.toml``."""
    local = _toml(catalog / 'local.toml') if (catalog / 'local.toml').exists() else {}
    clients = _merged(_toml(catalog / 'clients.toml'), local.get('clients', {}))
    retired = frozenset(_toml(catalog / 'retired.toml').get('skills', []))
    blocks = tuple(
        Block(client, kind, Path(clients[client][kind]['path']).expanduser())
        for client in _clients(clients, local.get('profile', {}))
        for kind in KINDS
        if kind in clients[client]
    )
    return Catalog(
        skills_root=catalog / 'skills',
        blocks=blocks,
        skills=_skills(catalog / 'skills', local, retired),
        packs=_packs(catalog / 'skillpacks', local),
        engine_owns=_engine_owns(local),
    )
