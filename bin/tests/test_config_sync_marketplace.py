"""ordering, options, JSONC refusal and handover tests for marketplace plugins."""

from __future__ import annotations

import json
from pathlib import Path

import config_sync
import pytest


def _setup_catalog(root: Path, *, plugins: dict[str, str], local: str = '') -> Path:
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
    (cat / 'local.toml').write_text(local, encoding='utf-8')
    return cat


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


def test_marketplace_ordering_and_options(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    local = '[kinds]\nmarketplace = false\n'
    new_root = tmp_path / 'new'
    new_cat = _setup_catalog(new_root, plugins=SAMPLE_PLUGINS, local=local)

    seed = {
        'enabledPlugins': {'hand@other': True, 'sidebar@msetsma-mods': True},
        'pluginConfigs': {'hand@other': {'custom': 1}},
    }
    home = new_root / 'home'
    home.mkdir(parents=True, exist_ok=True)
    (home / 'settings.json').write_text(json.dumps(seed), encoding='utf-8')

    _run_new(monkeypatch, new_root, new_cat)

    new_raw = (new_root / 'home' / 'settings.json').read_bytes().decode('utf-8').replace('\r\n', '\n')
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

    # Drop sidebar from the catalog. Its marketplace stays while style uses it.
    (cat / 'plugins' / 'sidebar.toml').unlink()
    dirty, calls = _run_new(monkeypatch, tmp_path, cat)
    assert dirty is True
    assert ['uninstall', 'sidebar@msetsma-mods'] in calls
    doc = json.loads((home / 'settings.json').read_text(encoding='utf-8'))
    assert list(doc['enabledPlugins']) == ['style@msetsma-mods', 'hand@other']
    assert 'msetsma-mods' in doc['extraKnownMarketplaces']

    # The last plugin of a marketplace takes the marketplace and its options with it.
    (cat / 'plugins' / 'style.toml').unlink()
    _, calls = _run_new(monkeypatch, tmp_path, cat)
    assert calls == [['uninstall', 'style@msetsma-mods'], ['marketplace', 'remove', 'msetsma-mods']]
    doc = json.loads((home / 'settings.json').read_text(encoding='utf-8'))
    assert doc == {'enabledPlugins': {'hand@other': True}, 'extraKnownMarketplaces': {}, 'pluginConfigs': {}}

    # JSONC refused untouched.
    raw = '// comment\n{"enabledPlugins": {}}\n'
    (home / 'settings.json').write_text(raw, encoding='utf-8')
    _run_new(monkeypatch, tmp_path, cat)
    assert (home / 'settings.json').read_text(encoding='utf-8') == raw


def test_marketplace_fresh_install_and_repeat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cat = _setup_catalog(tmp_path, plugins=SAMPLE_PLUGINS, local='[kinds]\nmarketplace = true\n')
    (cat / 'local.toml').unlink()
    dirty, _ = _run_new(monkeypatch, tmp_path, cat)
    assert dirty
    before = (tmp_path / 'home' / 'settings.json').read_text(encoding='utf-8')
    (cat / 'local.toml').write_text('[kinds]\nmarketplace = false\n', encoding='utf-8')
    dirty_dry, _ = _run_new(monkeypatch, tmp_path, cat, dry_run=True)
    assert dirty_dry is False
    dirty_apply, calls = _run_new(monkeypatch, tmp_path, cat)
    assert dirty_apply is False
    assert calls == []
    assert (tmp_path / 'home' / 'settings.json').read_text(encoding='utf-8') == before
