"""Equivalence, ordering, options, JSONC refusal and handover tests for marketplace plugins."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import config_sync
import pytest
from agentsync import common, marketplace as old_marketplace
from agentsync.catalog import load_catalogs, load_retired


def _setup_catalog(root: Path, *, plugins: dict[str, str], retired: Sequence[str] = (), local: str = '') -> Path:
    cat = root / 'catalog'
    (cat / 'plugins').mkdir(parents=True, exist_ok=True)
    for name, body in plugins.items():
        (cat / 'plugins' / f'{name}.toml').write_text(body, encoding='utf-8')
    home = root / 'home'
    clients = (
        f'[claude-code.plugins]\npath = "{(home / "settings.json").as_posix()}"\n'
        'style = "marketplace"\ncommand = ["claude", "plugin"]\n'
    )
    (cat / 'clients.toml').write_text(clients, encoding='utf-8')
    (cat / 'paths.toml').write_text('[vars]\nAGENT_HOME = "/repo"\n', encoding='utf-8')
    ret = ', '.join(f'"{r}"' for r in retired)
    (cat / 'retired.toml').write_text(f'plugins = [{ret}]\n', encoding='utf-8')
    (cat / 'local.toml').write_text(local, encoding='utf-8')
    return cat


def _run_old(monkeypatch: pytest.MonkeyPatch, cat: Path) -> list[list[str]]:
    calls: list[list[str]] = []
    monkeypatch.setattr(common, 'CATALOG', cat)
    monkeypatch.setattr(common.CONFIG, 'dry_run', False)
    monkeypatch.setattr(old_marketplace, 'run_plugin_cli', lambda _cli, args: calls.append(list(args)))
    local = common.load_local()
    ctx = common.build_context(local)
    cats = load_catalogs(ctx, local, local.get('profile', {}))
    clients = common.load_toml(cat / 'clients.toml')
    retired = load_retired(cat / 'retired.toml', ctx)
    old_marketplace.sync_marketplace_plugins(
        'claude-code', clients['claude-code']['plugins'], cats['plugins'], retired['plugins']
    )
    return calls


def _run_new(
    monkeypatch: pytest.MonkeyPatch, root: Path, cat: Path, *, dry_run: bool = False
) -> tuple[bool, list[list[str]]]:
    calls: list[list[str]] = []
    from agentkit import marketplace

    monkeypatch.setattr(marketplace, '_default_cli', lambda _cmd, args: calls.append(list(args)))
    places = config_sync.Places(cat, root / 'state')
    return config_sync.run(places, dry_run=dry_run, kinds=('marketplace',), within=root), calls


SAMPLE_PLUGINS = {
    'style': (
        'name = "style"\nplugin = "style@msetsma-mods"\norder = 10\nclients = ["claude-code"]\n'
        '[marketplace]\nsource = "directory"\npath = "${AGENT_HOME}/mods"\n'
        '[options]\ntheme = "mocha"\n'
    ),
    'sidebar': (
        'name = "sidebar"\nplugin = "sidebar@msetsma-mods"\nclients = ["claude-code"]\n'
        '[marketplace]\nsource = "directory"\npath = "${AGENT_HOME}/mods"\n'
    ),
}


def test_marketplace_equivalence_ordering_options_and_retirement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = '[kinds]\nmarketplace = false\n'
    old_root = tmp_path / 'old'
    new_root = tmp_path / 'new'
    old_cat = _setup_catalog(old_root, plugins=SAMPLE_PLUGINS, retired=['gone'], local=local)
    new_cat = _setup_catalog(new_root, plugins=SAMPLE_PLUGINS, retired=['gone'], local=local)

    seed = {
        'enabledPlugins': {'hand@other': True, 'sidebar@msetsma-mods': True, 'gone@old-mkt': True},
        'extraKnownMarketplaces': {'old-mkt': {'source': {'source': 'github', 'repo': 'a/b'}}},
        'pluginConfigs': {'hand@other': {'custom': 1}, 'gone@old-mkt': {'options': {'x': 1}}},
    }
    for root in (old_root, new_root):
        home = root / 'home'
        home.mkdir(parents=True, exist_ok=True)
        (home / 'settings.json').write_text(json.dumps(seed), encoding='utf-8')

    old_calls = _run_old(monkeypatch, old_cat)
    _, new_calls = _run_new(monkeypatch, new_root, new_cat)

    old_raw = (old_root / 'home' / 'settings.json').read_bytes().decode('utf-8').replace('\r\n', '\n')
    new_raw = (new_root / 'home' / 'settings.json').read_bytes().decode('utf-8').replace('\r\n', '\n')
    assert new_raw == old_raw
    assert new_calls == old_calls
    # Ranked 'style' loads first.
    doc = json.loads(new_raw)
    assert list(doc['enabledPlugins']) == ['style@msetsma-mods', 'hand@other', 'sidebar@msetsma-mods']
    # Second apply changes nothing.
    dirty, calls2 = _run_new(monkeypatch, new_root, new_cat)
    assert dirty is False
    assert calls2 == []


def test_marketplace_ownership_removes_dropped_plugin_and_refuses_jsonc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cat = _setup_catalog(tmp_path, plugins=SAMPLE_PLUGINS, local='[kinds]\nmarketplace = false\n')
    home = tmp_path / 'home'
    home.mkdir(parents=True, exist_ok=True)
    (home / 'settings.json').write_text(json.dumps({'enabledPlugins': {'hand@other': True}}), encoding='utf-8')
    dirty, _ = _run_new(monkeypatch, tmp_path, cat)
    assert dirty is True

    # Drop sidebar from catalog without adding to retired.toml.
    (cat / 'plugins' / 'sidebar.toml').unlink()
    dirty, calls = _run_new(monkeypatch, tmp_path, cat)
    assert dirty is True
    assert ['uninstall', 'sidebar@msetsma-mods'] in calls
    doc = json.loads((home / 'settings.json').read_text(encoding='utf-8'))
    assert list(doc['enabledPlugins']) == ['style@msetsma-mods', 'hand@other']

    # JSONC refused untouched.
    raw = '// comment\n{"enabledPlugins": {}}\n'
    (home / 'settings.json').write_text(raw, encoding='utf-8')
    _run_new(monkeypatch, tmp_path, cat)
    assert (home / 'settings.json').read_text(encoding='utf-8') == raw


def test_marketplace_handover_and_engine_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cat = _setup_catalog(tmp_path, plugins=SAMPLE_PLUGINS, local='[kinds]\nmarketplace = true\n')
    dirty, _ = _run_new(monkeypatch, tmp_path, cat)
    assert dirty is False
    assert not (tmp_path / 'home' / 'settings.json').exists()

    _run_old(monkeypatch, cat)
    before = (tmp_path / 'home' / 'settings.json').read_text(encoding='utf-8')
    (cat / 'local.toml').write_text('[kinds]\nmarketplace = false\n', encoding='utf-8')
    dirty_dry, _ = _run_new(monkeypatch, tmp_path, cat, dry_run=True)
    assert dirty_dry is False
    dirty_apply, calls = _run_new(monkeypatch, tmp_path, cat)
    assert dirty_apply is False
    assert calls == []
    assert (tmp_path / 'home' / 'settings.json').read_text(encoding='utf-8') == before
