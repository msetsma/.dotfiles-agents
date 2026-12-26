"""MCP servers: per-client rendering, JSON/JSONC merge and Codex TOML merge."""

from __future__ import annotations

import logging
from collections.abc import Mapping, MutableMapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any

from .context import ENV_REF
from .errors import CatalogError, SyncError
from .files import dump_json, read_json, read_text, write_atomic
from .ownership import Record, save_record
from .report import Diff, log_diff, warn_commented
from .source import Block, Source


__all__ = ['KIND', 'ServeSpec', 'Server', 'load_servers', 'sync_mcp']

KIND = 'mcp'
SERVE_PORTS = range(8101, 8200)
# The search daemon of the notes server: a macOS LaunchAgent made outside this repo, qmd.toml on Windows.
RESERVED_PORTS = {8181: 'qmd'}
HTTP_STYLES = frozenset({'claude-code', 'codex', 'antigravity'})
SERVE_PLATFORMS = ('darwin', 'win32')
CODEX_KEYS = ('command', 'args', 'env')
CODEX_SELF_KEYS = frozenset({'tools'})

log = logging.getLogger('agentkit')


@dataclass(frozen=True)
class WindowsServe:
    """The ``[serve.win32]`` part: how Windows starts a server without the mise and uv launchers."""

    launch: tuple[str, ...]
    setup: tuple[tuple[str, ...], ...]
    cwd: str
    python: str
    host: str
    bridge: str


@dataclass(frozen=True)
class ServeSpec:
    """A server's ``[serve]`` configuration on a platform that serves it."""

    port: int
    url: str
    clients: frozenset[str]
    headers: Mapping[str, str]
    args: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=dict)
    windows: WindowsServe | None = None


@dataclass(frozen=True)
class Server:
    """One MCP server definition from ``catalog/mcp/*.toml``."""

    name: str
    kind: str
    clients: frozenset[str]
    extra: Mapping[str, Mapping[str, Any]]
    command: str = ''
    args: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=dict)
    url: str = ''
    headers: Mapping[str, str] = field(default_factory=dict)
    serve: ServeSpec | None = None


def _served_here(raw: Mapping[str, Any], platform: str) -> bool:
    """Whether ``[serve]`` applies on ``platform``. Without ``platforms`` it means macOS."""
    if 'serve' not in raw:
        return False
    platforms = raw['serve'].get('platforms', ['darwin'])
    unknown = [p for p in platforms if p not in SERVE_PLATFORMS]
    if unknown:
        raise CatalogError(f'{raw["name"]}: [serve] platforms {unknown} not in {list(SERVE_PLATFORMS)}')
    return platform in platforms


def _argv(command: Sequence[str], source: Source) -> tuple[str, ...]:
    program, prefix = source.context.command(source.context.expand(command[0]))
    return (program, *prefix, *(source.context.expand(arg) for arg in command[1:]))


def _load_windows(raw: Mapping[str, Any], source: Source) -> WindowsServe:
    name = raw['name']
    table = raw['serve'].get('win32', {})
    if not table.get('cwd'):
        raise CatalogError(f'{name}: serving on Windows needs cwd under [serve.win32]')
    context = source.context
    python = context.vars.get('SERVE_PYTHON')
    if not isinstance(python, str) or not python:
        raise CatalogError(f'{name}: [serve] needs SERVE_PYTHON under [vars] in catalog/local.toml')
    launch = table.get('launch') or [raw['launch']['command'], *raw['launch'].get('args', [])]
    return WindowsServe(
        launch=_argv(launch, source),
        setup=tuple(_argv(step, source) for step in table.get('setup', [])),
        cwd=context.expand(table['cwd']),
        python=python,
        host=context.expand('${AGENT_HOME}/bin/serve_host.py'),
        bridge=context.expand('${AGENT_HOME}/bin/mcp_bridge.py'),
    )


def _load_serve(raw: Mapping[str, Any], env: Mapping[str, str], source: Source) -> ServeSpec:
    name = raw['name']
    serve = raw['serve']
    if serve.get('mode', 'native') != 'native':
        raise CatalogError(f'{name}: [serve] mode {serve["mode"]!r} is not supported yet; only "native"')
    port = serve.get('port')
    if not isinstance(port, int) or isinstance(port, bool) or port not in SERVE_PORTS:
        raise CatalogError(
            f'{name}: [serve] port must be an integer in {SERVE_PORTS.start}-{SERVE_PORTS.stop - 1}, got {port!r}'
        )
    if RESERVED_PORTS.get(port, name) != name:
        raise CatalogError(f'{name}: [serve] port {port} is taken by {RESERVED_PORTS[port]}')
    token = source.context.vars.get('MCP_SERVE_TOKEN')
    if not isinstance(token, str) or not token:
        raise CatalogError(f'{name}: [serve] needs MCP_SERVE_TOKEN under [vars] in catalog/local.toml')
    serve_args = tuple(source.context.expand(a) for a in serve.get('args', []))
    on_windows = source.platform == 'win32'
    # launchd starts jobs with a near-empty environment; Task Scheduler gives them the user's.
    base_env = (
        {}
        if on_windows
        else {'HOME': str(source.context.vars['HOME']), 'PATH': str(source.context.vars.get('SERVE_PATH', ''))}
    )
    serve_env = {**base_env, **env, 'MCP_BEARER_TOKEN': token}
    return ServeSpec(
        port=port,
        url=f'http://127.0.0.1:{port}{serve.get("path", "/mcp")}',
        clients=frozenset(serve.get('clients', raw.get('clients', []))),
        headers={'Authorization': f'Bearer {token}'},
        args=serve_args,
        env=serve_env,
        windows=_load_windows(raw, source) if on_windows else None,
    )


def _build_local(raw: Mapping[str, Any], source: Source) -> Server:
    launch = raw['launch']
    cmd, prefix = source.context.command(launch['command'])
    args = prefix + [source.context.expand(a) for a in launch.get('args', [])]
    pkg = raw.get('package', {})
    if pkg.get('manager') == 'npm' and pkg.get('name'):
        token = f'{pkg["name"]}@{pkg.get("ref") or "latest"}'
        args = [a.replace('{{package}}', token) for a in args]
    env = {k: source.context.expand(v) for k, v in raw.get('env', {}).items()}
    serve = _load_serve(raw, env, source) if _served_here(raw, source.platform) else None
    return Server(
        name=raw['name'],
        kind='local',
        clients=frozenset(raw.get('clients', [])),
        extra=raw.get('extra', {}),
        command=cmd,
        args=tuple(args),
        env=env,
        serve=serve,
    )


def _build_server(raw: Mapping[str, Any], source: Source) -> Server:
    kind = raw.get('kind', 'local')
    if kind == 'local':
        return _build_local(raw, source)
    if kind == 'remote':
        remote = raw['remote']
        return Server(
            name=raw['name'],
            kind='remote',
            clients=frozenset(raw.get('clients', [])),
            extra=raw.get('extra', {}),
            url=source.context.expand(remote['url']),
            headers={k: source.context.expand(v) for k, v in remote.get('headers', {}).items()},
        )
    raise CatalogError(f'{raw["name"]}: unknown mcp kind {kind!r}')


def load_servers(source: Source) -> tuple[Server, ...]:
    """Load all profile-selected MCP servers and validate ``[serve]`` ports."""
    raws = [item for item in source.items(KIND) if source.wants(item)]
    for line in source.unsupported(KIND, KIND, raws):
        log.warning('config-sync: warning: %s', line)
    servers = tuple(_build_server(raw, source) for raw in raws)
    seen: dict[int, str] = {}
    for srv in servers:
        if srv.serve is None:
            continue
        if srv.serve.port in seen:
            raise CatalogError(
                f'[serve] port {srv.serve.port} is used by both {seen[srv.serve.port]!r} and {srv.name!r}'
            )
        seen[srv.serve.port] = srv.name
    return servers


def _render_http(url: str, headers: Mapping[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {'type': 'http', 'url': url}
    if headers:
        out['headers'] = dict(headers)
    return out


def _render_bridge(windows: WindowsServe, job: Path) -> dict[str, Any]:
    """Claude Desktop takes a command, never a URL: a small process that only connects."""
    return {'command': windows.python, 'args': [windows.bridge, job.as_posix()]}


def _render_codex(srv: Server, url: str, headers: Mapping[str, str], *, is_local: bool) -> dict[str, Any]:
    if is_local:
        return {'command': srv.command, 'args': list(srv.args), 'env': dict(srv.env)}
    return {'url': url, 'http_headers': dict(headers)} if headers else {'url': url}


def _render_antigravity(srv: Server, url: str, headers: Mapping[str, str], *, is_local: bool) -> dict[str, Any]:
    if is_local:
        return {'command': srv.command, 'args': list(srv.args), 'env': dict(srv.env)}
    return {'serverUrl': url, 'headers': dict(headers)} if headers else {'serverUrl': url}


def _render(srv: Server, cli: Mapping[str, Any], client: str, state: Path) -> dict[str, Any]:
    style = cli['style']
    use_http = srv.serve is not None and style in HTTP_STYLES and client in srv.serve.clients
    is_local = srv.kind == 'local' and not use_http
    url = srv.serve.url if use_http and srv.serve is not None else srv.url
    headers = srv.serve.headers if use_http and srv.serve is not None else srv.headers

    if style == 'claude-code':
        out = (
            {'type': 'stdio', 'command': srv.command, 'args': list(srv.args), 'env': dict(srv.env)}
            if is_local
            else _render_http(url, headers)
        )
    elif style == 'claude-desktop':
        if srv.serve is not None and srv.serve.windows is not None and client in srv.serve.clients:
            out = _render_bridge(srv.serve.windows, state / 'serve' / f'{srv.name}.json')
        elif is_local:
            out = {'command': srv.command, 'args': list(srv.args)}
            env = dict(srv.env)
            if cli.get('inject_path'):
                env.setdefault('PATH', cli['inject_path'])
            if env:
                out['env'] = env
        else:
            out = _render_http(url, headers)
    elif style == 'codex':
        out = _render_codex(srv, url, headers, is_local=is_local)
    elif style == 'antigravity':
        out = _render_antigravity(srv, url, headers, is_local=is_local)
    else:
        raise CatalogError(f'[{client}] unsupported mcp style {style!r}')

    out.update(srv.extra.get(client, {}))
    return out


def _deep_get(doc: dict[str, Any], keys: list[str]) -> dict[str, Any]:
    node = doc
    for key in keys:
        node = node.setdefault(key, {})
    return node


def _diff_map(existing: Mapping[str, Any], desired: Mapping[str, Any], drop: frozenset[str]) -> Diff:
    added = tuple(sorted(n for n in desired if n not in existing))
    changed = tuple(sorted(n for n in desired if n in existing and existing[n] != desired[n]))
    removed = tuple(sorted(n for n in existing if n in drop))
    return Diff(added, changed, removed)


def _sync_json(
    block: Block, desired: dict[str, dict[str, Any]], record: Record, record_path: Path, *, dry_run: bool
) -> tuple[bool, Record]:
    target = block.path
    jf = read_json(target)
    container = _deep_get(jf.doc, block.table['container'])
    drop = record.names(target, KIND) - set(desired)
    diff = _diff_map(container, desired, drop)
    log_diff(log, block.client, KIND, target, diff, dry_run=dry_run)
    if jf.commented:
        if diff.dirty:
            warn_commented(log, target, dry_run=dry_run)
        return diff.dirty, record
    if dry_run:
        return diff.dirty, record

    if diff.dirty:
        save_record(record_path, record.starting(target, KIND, sorted(set(desired) | set(diff.removed))))
        for name in diff.removed:
            container.pop(name, None)
        container.update(desired)
        write_atomic(target, dump_json(jf.doc), newline=jf.newline)
    if diff.dirty or not record.has_seen(target, KIND):
        record = record.finished(target, KIND, sorted(desired))
        save_record(record_path, record)
    return diff.dirty, record


def _plain(value: object) -> object:
    unwrap = getattr(value, 'unwrap', None)
    return unwrap() if callable(unwrap) else value


def _read_codex(table: MutableMapping[str, Any], desired: Mapping[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for name in table:
        entry = table[name]
        if name in desired:
            present = [k for k in entry if k not in CODEX_SELF_KEYS]
            keys = list(dict.fromkeys([*desired[name], *present]))
        else:
            keys = list(CODEX_KEYS)
        out[name] = {k: _plain(entry.get(k, {} if k == 'env' else None)) for k in keys}
    return out


def _write_codex_entry(tomlkit: ModuleType, entry: MutableMapping[str, Any], srv: Mapping[str, Any]) -> None:
    for key in [k for k in entry if k not in srv and k not in CODEX_SELF_KEYS]:
        del entry[key]
    for key, value in srv.items():
        if key == 'env' and not value:
            if 'env' in entry:
                del entry['env']
            continue
        if isinstance(value, dict):
            sub = tomlkit.table()
            for k, v in value.items():
                sub[k] = v
            entry[key] = sub
        else:
            entry[key] = value


def _sync_codex(
    block: Block, desired: dict[str, dict[str, Any]], record: Record, record_path: Path, *, dry_run: bool
) -> tuple[bool, Record]:
    try:
        import tomlkit
    except ModuleNotFoundError as exc:
        raise SyncError('codex client needs tomlkit') from exc
    target = block.path
    found = read_text(target)
    doc = tomlkit.parse(found.body) if found.exists else tomlkit.document()
    table = doc.get('mcp_servers')
    if table is None:
        table = tomlkit.table()
        doc['mcp_servers'] = table

    # Codex sends headers as written, so an entry with an unfilled ${VAR} could not sign in.
    local_desired = {
        n: s for n, s in desired.items() if not ENV_REF.search(' '.join(s.get('http_headers', {}).values()))
    }
    existing = _read_codex(table, local_desired)
    drop = record.names(target, KIND) - set(local_desired)
    diff = _diff_map(existing, local_desired, drop)
    log_diff(log, block.client, KIND, target, diff, dry_run=dry_run)
    if dry_run:
        return diff.dirty, record

    if diff.dirty:
        save_record(record_path, record.starting(target, KIND, sorted(set(local_desired) | set(diff.removed))))
        for name in diff.removed:
            if name in table:
                del table[name]
        for name, srv in local_desired.items():
            entry = table[name] if name in table else tomlkit.table()
            table[name] = entry
            _write_codex_entry(tomlkit, entry, srv)
        write_atomic(target, tomlkit.dumps(doc), newline=found.newline)
    if diff.dirty or not record.has_seen(target, KIND):
        record = record.finished(target, KIND, sorted(local_desired))
        save_record(record_path, record)
    return diff.dirty, record


def sync_mcp(source: Source, record: Record, record_path: Path, *, dry_run: bool) -> tuple[bool, Record]:
    """Sync MCP servers for every selected client that declares an ``mcp`` block."""
    servers = load_servers(source)
    dirty = False
    for block in source.blocks((KIND,)):
        table = source.context.expand(block.table)
        desired = {
            srv.name: _render(srv, table, block.client, record_path.parent)
            for srv in servers
            if block.client in srv.clients
        }
        fmt = block.table['format']
        if fmt in ('json', 'jsonc'):
            changed, record = _sync_json(block, desired, record, record_path, dry_run=dry_run)
        elif fmt == 'toml':
            changed, record = _sync_codex(block, desired, record, record_path, dry_run=dry_run)
        else:
            raise CatalogError(f'[{block.client}] unsupported mcp format {fmt!r}')
        dirty |= changed
    return dirty, record
