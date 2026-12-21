"""Equivalence, hand-written protection, JSONC refusal and handover tests for hooks."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path

import config_sync
import pytest
from agentkit.errors import CatalogError
from agentsync import common
from agentsync.catalog import load_catalogs, load_retired
from agentsync.hooks import sync_hooks as old_sync_hooks


def _setup_catalog(root: Path, *, hooks: dict[str, str], retired: Sequence[str] = (), local: str = '') -> Path:
    cat = root / 'catalog'
    (cat / 'hooks').mkdir(parents=True, exist_ok=True)
    for name, body in hooks.items():
        (cat / 'hooks' / f'{name}.toml').write_text(body, encoding='utf-8')
    home = root / 'home'
    clients = (
        f'[claude-code.hooks]\npath = "{(home / "claude-settings.json").as_posix()}"\nformat = "json"\n'
        'container = ["hooks"]\nstyle = "claude-code"\n\n'
        f'[codex.hooks]\npath = "{(home / "codex-hooks.json").as_posix()}"\nformat = "json"\n'
        'container = ["hooks"]\nstyle = "codex"\n'
    )
    (cat / 'clients.toml').write_text(clients, encoding='utf-8')
    (cat / 'paths.toml').write_text('[vars]\nAGENT_HOME = "/repo"\n', encoding='utf-8')
    ret = ', '.join(f'"{r}"' for r in retired)
    (cat / 'retired.toml').write_text(f'hook_commands = [{ret}]\n', encoding='utf-8')
    (cat / 'local.toml').write_text(local, encoding='utf-8')
    return cat


def _run_old(monkeypatch: pytest.MonkeyPatch, cat: Path) -> None:
    monkeypatch.setattr(common, 'CATALOG', cat)
    monkeypatch.setattr(common.CONFIG, 'dry_run', False)
    local = common.load_local()
    ctx = common.build_context(local)
    cats = load_catalogs(ctx, local, local.get('profile', {}))
    clients = common.load_toml(cat / 'clients.toml')
    retired = load_retired(cat / 'retired.toml', ctx)
    for client, blocks in clients.items():
        old_sync_hooks(client, blocks['hooks'], cats['hooks'], retired['hook_commands'])


def _run_new(root: Path, cat: Path, *, dry_run: bool = False) -> bool:
    places = config_sync.Places(cat, root / 'state')
    return config_sync.run(places, dry_run=dry_run, kinds=('hooks',), within=root)


SAMPLE_HOOKS = {
    'py-edit': (
        'name = "py-edit"\nevent = "PostToolUse"\nmatcher = "Edit|Write"\nclients = ["claude-code", "codex"]\n'
        '[command]\nrun = "${AGENT_HOME}/bin/clean-python"\ntimeout = 15\nstatusMessage = "Checking Python"\n'
    ),
    'py-stop': (
        'name = "py-stop"\nevent = "Stop"\nmatcher = ""\nclients = ["claude-code"]\n'
        '[command]\nrun = "${AGENT_HOME}/bin/clean-python --stop-check"\n'
    ),
}


def test_hooks_equivalence_and_user_group_protection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    local = '[kinds]\nhooks = false\n'
    old_root = tmp_path / 'old'
    new_root = tmp_path / 'new'
    old_cat = _setup_catalog(old_root, hooks=SAMPLE_HOOKS, retired=['old-cmd'], local=local)
    new_cat = _setup_catalog(new_root, hooks=SAMPLE_HOOKS, retired=['old-cmd'], local=local)

    # Seed a hand-written group, a retired group, and a drifted catalog group.
    seed = {
        'theme': 'dark',
        'hooks': {
            'PostToolUse': [
                {'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': 'user-hook'}]},
                {'matcher': 'OldMatcher', 'hooks': [{'type': 'command', 'command': '/repo/bin/clean-python'}]},
                {'matcher': '', 'hooks': [{'type': 'command', 'command': 'old-cmd'}]},
            ]
        },
    }
    for root in (old_root, new_root):
        home = root / 'home'
        home.mkdir(parents=True, exist_ok=True)
        (home / 'claude-settings.json').write_text(json.dumps(seed), encoding='utf-8')

    _run_old(monkeypatch, old_cat)
    _run_new(new_root, new_cat)

    for fname in ('claude-settings.json', 'codex-hooks.json'):
        assert json.loads((new_root / 'home' / fname).read_text(encoding='utf-8')) == json.loads(
            (old_root / 'home' / fname).read_text(encoding='utf-8')
        )
    # User group stayed first.
    claude_hooks = json.loads((new_root / 'home' / 'claude-settings.json').read_text(encoding='utf-8'))['hooks']
    assert claude_hooks['PostToolUse'][0]['hooks'][0]['command'] == 'user-hook'
    assert _run_new(new_root, new_cat) is False


def test_hooks_ownership_removes_dropped_hook_and_refuses_jsonc(tmp_path: Path) -> None:
    cat = _setup_catalog(tmp_path, hooks=SAMPLE_HOOKS, local='[kinds]\nhooks = false\n')
    assert _run_new(tmp_path, cat) is True

    # Drop py-stop from catalog without adding to retired.toml.
    (cat / 'hooks' / 'py-stop.toml').unlink()
    assert _run_new(tmp_path, cat) is True
    claude_hooks = json.loads((tmp_path / 'home' / 'claude-settings.json').read_text(encoding='utf-8'))['hooks']
    assert 'Stop' not in claude_hooks
    assert _run_new(tmp_path, cat) is False

    # JSONC target is refused untouched.
    raw = '// comment\n{"hooks": {}}\n'
    (tmp_path / 'home' / 'codex-hooks.json').write_text(raw, encoding='utf-8')
    _run_new(tmp_path, cat)
    assert (tmp_path / 'home' / 'codex-hooks.json').read_text(encoding='utf-8') == raw


def test_hooks_handover_and_duplicate_key_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cat = _setup_catalog(tmp_path, hooks=SAMPLE_HOOKS, local='[kinds]\nhooks = true\n')
    assert _run_new(tmp_path, cat) is False
    assert not (tmp_path / 'home' / 'claude-settings.json').exists()

    _run_old(monkeypatch, cat)
    before = json.loads((tmp_path / 'home' / 'claude-settings.json').read_text(encoding='utf-8'))
    (cat / 'local.toml').write_text('[kinds]\nhooks = false\n', encoding='utf-8')
    assert _run_new(tmp_path, cat, dry_run=True) is False
    assert _run_new(tmp_path, cat) is False
    assert json.loads((tmp_path / 'home' / 'claude-settings.json').read_text(encoding='utf-8')) == before

    # Duplicate (event, command) in same client raises CatalogError.
    dup = {
        'h1': 'name = "h1"\nevent = "Stop"\nclients = ["claude-code"]\n[command]\nrun = "same"\n',
        'h2': 'name = "h2"\nevent = "Stop"\nclients = ["claude-code"]\n[command]\nrun = "same"\n',
    }
    dup_cat = _setup_catalog(tmp_path / 'dup', hooks=dup, local='[kinds]\nhooks = false\n')
    with pytest.raises(CatalogError, match='share event'):
        _run_new(tmp_path / 'dup', dup_cat)
