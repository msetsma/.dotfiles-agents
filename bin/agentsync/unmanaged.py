"""Report what is installed in a client but not managed by the catalog.

Read-only. An item is managed when the catalog sends it to that client (or it
came from a skill pack that does). Everything else is listed, so drift shows up
instead of being skipped in silence. Items another app owns are allowed, with a
reason, in ``catalog/external.toml`` or ``[[allow]]`` in ``catalog/local.toml``.
"""

from __future__ import annotations

import tomllib
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path

from . import common
from .common import die, load_toml, read_json_config
from .marketplace import market_of
from .packages import package_id
from .skillpacks import SKILL_FILE, Pack, installed_skills


__all__ = ['Allow', 'Found', 'find_unmanaged', 'load_allowed']


@dataclass(frozen=True, order=True)
class Found:
    """One installed item the catalog does not send to ``client``."""

    client: str
    kind: str
    name: str


@dataclass(frozen=True)
class Allow:
    """Items another app owns: ``names`` are shell-style patterns."""

    client: str
    kind: str
    names: tuple[str, ...]

    def covers(self, found: Found) -> bool:
        same = self.client == found.client and self.kind == found.kind
        return same and any(found.name == p or fnmatchcase(found.name, p) for p in self.names)


def load_allowed(local: Mapping) -> list[Allow]:
    """``[[allow]]`` entries from ``external.toml`` and ``local.toml``; each needs a reason."""
    shared = common.CATALOG / 'external.toml'
    entries = [*(load_toml(shared).get('allow', []) if shared.is_file() else []), *local.get('allow', [])]
    for entry in entries:
        missing = [key for key in ('client', 'kind', 'names', 'reason') if not entry.get(key)]
        if missing:
            die(f'[[allow]] entry {entry} needs {", ".join(missing)}')
        if not isinstance(entry['names'], list):
            die(f'[[allow]] entry {entry}: names must be a list')
    return [Allow(e['client'], e['kind'], tuple(e['names'])) for e in entries]


# --------------------------------------------------------------------------- #
# one reader per client block: (kind, name) of everything not from the catalog
# --------------------------------------------------------------------------- #
type Items = Iterable[tuple[str, str]]
type Reader = Callable[[str, Mapping, Mapping], Items]


def _for_client(client: str, items: Mapping[str, Mapping]) -> dict[str, Mapping]:
    return {name: item for name, item in items.items() if client in item['clients']}


def _read_config(path: Path) -> dict:
    if path.suffix != '.toml':
        return read_json_config(path)[0]
    if not path.is_file():
        return {}
    try:
        doc = load_toml(path)
    except tomllib.TOMLDecodeError as exc:
        die(f'{path}: not valid TOML: {exc}')
    return doc


def _subtree(doc: Mapping, keys: Sequence[str]) -> Mapping:
    for key in keys:
        doc = doc.get(key, {})
    return doc


def _entries(base: Path) -> list[Path]:
    return sorted(base.iterdir()) if base.is_dir() else []


def _is_catalog_link(entry: Path, kind: str) -> bool:
    """True for a symlink into ``catalog/<kind>``, which sync adds and removes itself."""
    return entry.is_symlink() and entry.resolve().is_relative_to((common.CATALOG / kind).resolve())


def _mcp(client: str, cli: Mapping, catalogs: Mapping) -> Items:
    servers = _subtree(_read_config(Path(cli['path']).expanduser()), cli['container'])
    return [('mcp', name) for name in servers if name not in _for_client(client, catalogs['mcp'])]


def _skills(client: str, cli: Mapping, catalogs: Mapping) -> Items:
    """Skill folders that are neither catalog links nor copies a pack installed."""
    packs = [Pack.from_item(item) for item in _for_client(client, catalogs['skillpacks']).values()]
    copied = {name for pack in packs for name in installed_skills(pack)}
    folders = [entry for entry in _entries(Path(cli['path']).expanduser()) if (entry / SKILL_FILE).is_file()]
    return [('skills', f.name) for f in folders if not _is_catalog_link(f, 'skills') and f.name not in copied]


def _plugins(client: str, cli: Mapping, catalogs: Mapping) -> Items:
    path = Path(cli['path']).expanduser()
    if cli.get('style') != 'marketplace':
        files = [e for e in _entries(path) if e.suffix in {'.ts', '.js'}]
        return [('plugins', e.name) for e in files if not _is_catalog_link(e, 'plugins')]
    doc = _read_config(path)
    ids = {item['id'] for item in _for_client(client, catalogs['plugins']).values() if 'id' in item}
    markets = {market_of(plugin_id) for plugin_id in ids}
    plugins = [('plugins', i) for i in doc.get('enabledPlugins', {}) if i not in ids]
    return [*plugins, *(('marketplaces', m) for m in doc.get('extraKnownMarketplaces', {}) if m not in markets)]


def _hooks(client: str, cli: Mapping, catalogs: Mapping) -> Items:
    wanted = {item['command'] for item in _for_client(client, catalogs['hooks']).values()}
    events = _subtree(_read_config(Path(cli['path']).expanduser()), cli['container'])
    hooks = [hook for groups in events.values() for group in groups for hook in group.get('hooks', [])]
    commands = {hook.get('command') or f'({hook.get("type", "unknown")} hook)' for hook in hooks}
    return [('hooks', command) for command in commands if command not in wanted]


def _packages(client: str, cli: Mapping, catalogs: Mapping) -> Items:
    wanted = {package_id(item['source']) for item in _for_client(client, catalogs['packages']).values()}
    entries = _read_config(Path(cli['path']).expanduser()).get('packages', [])
    installed = {package_id(e['source'] if isinstance(e, dict) else e) for e in entries}
    extensions = _entries(Path(cli['extensions']).expanduser()) if 'extensions' in cli else []
    return [*(('packages', p) for p in installed - wanted), *(('extensions', e.name) for e in extensions)]


def _codex_plugins(client: str, cli: Mapping, catalogs: Mapping) -> Items:
    """The catalog has no Codex plugins, so every one Codex lists is unmanaged."""
    doc = _read_config(Path(cli['path']).expanduser())
    return [(kind, name) for kind in ('plugins', 'marketplaces') for name in doc.get(kind, {})]


READERS: Mapping[str, Reader] = {
    'mcp': _mcp,
    'skills': _skills,
    'skillpacks': _skills,
    'plugins': _plugins,
    'hooks': _hooks,
    'packages': _packages,
    'codex_plugins': _codex_plugins,
}


# --------------------------------------------------------------------------- #
# the report
# --------------------------------------------------------------------------- #
def _is_retired(block: str, name: str, retired: Mapping[str, Sequence[str]]) -> bool:
    """True when sync removes the item by name, so its diff already shows it.

    Sync unlinks retired skills but never deletes a real folder, and it never
    touches Codex plugins, so those stay in the report.
    """
    match block:
        case 'mcp':
            return name in retired['mcp']
        case 'hooks':
            return name in retired['hook_commands']
        case 'packages':
            return name in {package_id(source) for source in retired['packages']}
        case 'plugins':
            return '@' in name and name.partition('@')[0] in retired['plugins']
        case _:
            return False


def find_unmanaged(
    clients: Mapping[str, Mapping], catalogs: Mapping, retired: Mapping[str, Sequence[str]], allowed: Sequence[Allow]
) -> list[Found]:
    """Everything installed in ``clients`` that is not managed, retired or allowed."""
    found = {
        Found(client, kind, name)
        for client, blocks in clients.items()
        for block, cli in blocks.items()
        if block in READERS
        for kind, name in READERS[block](client, cli, catalogs)
        if not _is_retired(block, name, retired)
    }
    return sorted(item for item in found if not any(allow.covers(item) for allow in allowed))
