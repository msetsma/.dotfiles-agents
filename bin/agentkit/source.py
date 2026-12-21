"""The catalog as one machine sees it: its files, ``local.toml`` and the profile.

Reads what the old engine reads (``catalog/<kind>/*.toml``, ``clients.toml``,
``retired.toml`` and the untracked ``local.toml`` with its ``[profile]``,
``[clients]``, ``[<kind>.<name>]`` and ``[kinds]`` tables) and imports nothing
from the engine, so it stays when the engine goes.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .context import Context, load_context
from .errors import CatalogError
from .files import read_toml


__all__ = ['Block', 'Source', 'load_source', 'merged']


def merged(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    """``override`` laid over ``base``, tables merged key by key."""
    both = {k for k in override if isinstance(base.get(k), Mapping) and isinstance(override[k], Mapping)}
    return {**base, **override, **{k: merged(base[k], override[k]) for k in both}}


@dataclass(frozen=True)
class Block:
    """One ``[<client>.<kind>]`` table of a selected client."""

    client: str
    kind: str
    table: Mapping[str, Any]

    @property
    def path(self) -> Path:
        """The folder or file this kind goes to for this client."""
        return Path(self.table['path']).expanduser()


@dataclass(frozen=True)
class Source:
    """A catalog folder with this machine's ``local.toml`` laid over it."""

    root: Path
    local: Mapping[str, Any]
    clients: Mapping[str, Mapping[str, Any]]
    selected: tuple[str, ...]
    context: Context
    platform: str

    def items(self, kind: str) -> list[dict[str, Any]]:
        """Every ``catalog/<kind>/*.toml`` with its ``local.toml [<kind>.<name>]`` override merged in."""
        folder = self.root / kind
        raws = [(path, read_toml(path)) for path in sorted(folder.glob('*.toml'))]
        missing = [path.name for path, raw in raws if 'name' not in raw]
        if missing:
            raise CatalogError(f'{folder}: no name in {", ".join(missing)}')
        return [merged(raw, self.local.get(kind, {}).get(raw['name'], {})) for _, raw in raws]

    def wants(self, item: Mapping[str, Any]) -> bool:
        """False when the profile leaves ``item`` out by name or by tag."""
        profile = self.local.get('profile', {})
        excluded = item['name'] in profile.get('exclude', [])
        return not excluded and not set(item.get('tags', [])) & set(profile.get('exclude_tags', []))

    def retired(self, kind: str) -> list[str]:
        """The ``retired.toml`` list for ``kind``, with ``~`` and catalog variables filled in."""
        return self.context.expand(read_toml(self.root / 'retired.toml').get(kind, []))

    def blocks(self, kinds: Iterable[str]) -> tuple[Block, ...]:
        """The tables named ``kinds`` of each selected client, client by client."""
        names = tuple(kinds)
        return tuple(
            Block(client, kind, self.clients[client][kind])
            for client in self.selected
            for kind in names
            if kind in self.clients[client]
        )

    def engine_owns(self, kinds: Iterable[str]) -> frozenset[str]:
        """The kinds the old engine still manages: every one ``[kinds]`` does not turn off."""
        table = self.local.get('kinds', {})
        if not isinstance(table, Mapping):
            raise CatalogError('catalog/local.toml [kinds] must be a table')
        return frozenset(kind for kind in kinds if table.get(kind, True) is not False)

    def unsupported(self, kind: str, block: str, items: Iterable[Mapping[str, Any]]) -> list[str]:
        """A line for each item that lists a selected client with no ``[<client>.<block>]`` table."""
        return [
            f'{kind} {item["name"]!r} lists {client}, which has no [{client}.{block}] block; skipped'
            for item in items
            for client in item.get('clients', [])
            if client in self.selected and block not in self.clients[client]
        ]


def _selected(clients: Mapping[str, Mapping[str, Any]], profile: Mapping[str, Any]) -> tuple[str, ...]:
    """The clients this machine syncs: the profile's list, ``"auto"``, or all of them."""
    wanted = profile.get('clients')
    if wanted is None:
        return tuple(clients)
    if wanted != 'auto':
        unknown = [name for name in wanted if name not in clients]
        if unknown:
            raise CatalogError(f'unknown client(s): {", ".join(unknown)}')
        return tuple(name for name in clients if name in wanted)
    paths = {c: [Path(b['path']).expanduser() for b in blocks.values() if 'path' in b] for c, blocks in clients.items()}
    return tuple(client for client, found in paths.items() if any(p.parent.exists() for p in found))


def load_source(catalog: Path, platform: str) -> Source:
    """The catalog under ``catalog`` for a machine running ``platform`` (``sys.platform``)."""
    local = read_toml(catalog / 'local.toml') if (catalog / 'local.toml').exists() else {}
    clients = merged(read_toml(catalog / 'clients.toml'), local.get('clients', {}))
    selected = _selected(clients, local.get('profile', {}))
    return Source(catalog, local, clients, selected, load_context(catalog, local), platform)
