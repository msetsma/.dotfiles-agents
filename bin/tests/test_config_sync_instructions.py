"""Equivalence and handover tests for the instructions replacement."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import config_sync
import pytest
from agentsync import common
from agentsync.catalog import load_catalogs, load_retired
from agentsync.instructions import sync_instructions as old_sync_instructions


@dataclass(frozen=True)
class Case:
    name: str
    initial: str | None
    items: dict[str, tuple[list[str], str, list[str]]]
    retired: list[str]
    local: str


def _write_catalog(
    root: Path,
    *,
    instructions: dict[str, tuple[list[str], str, list[str]]],
    retired: Sequence[str] = (),
    local: str = '',
) -> Path:
    cat = root / 'catalog'
    (cat / 'instructions').mkdir(parents=True, exist_ok=True)
    for name, (clients, text, tags) in instructions.items():
        clients_toml = ', '.join(f'"{c}"' for c in clients)
        tags_toml = ', '.join(f'"{t}"' for t in tags)
        (cat / 'instructions' / f'{name}.toml').write_text(
            f'name = "{name}"\nclients = [{clients_toml}]\ntags = [{tags_toml}]\n', encoding='utf-8'
        )
        (cat / 'instructions' / f'{name}.md').write_text(text, encoding='utf-8')
    target = (root / 'home' / 'CLAUDE.md').as_posix()
    (cat / 'clients.toml').write_text(f'[claude-code.instructions]\npath = "{target}"\n', encoding='utf-8')
    (cat / 'paths.toml').write_text('[vars]\nAGENT_HOME = "~/.dotfiles-agents"\n', encoding='utf-8')
    retired_toml = ', '.join(f'"{r}"' for r in retired)
    (cat / 'retired.toml').write_text(f'instructions = [{retired_toml}]\n', encoding='utf-8')
    (cat / 'local.toml').write_text(local, encoding='utf-8')
    return cat


def _run_old(monkeypatch: pytest.MonkeyPatch, cat: Path) -> bool:
    monkeypatch.setattr(common, 'CATALOG', cat)
    monkeypatch.setattr(common.CONFIG, 'dry_run', False)
    local = common.load_local()
    ctx = common.build_context(local)
    cats = load_catalogs(ctx, local, local.get('profile', {}))
    clients = common.load_toml(cat / 'clients.toml')
    retired = load_retired(cat / 'retired.toml', ctx)
    return old_sync_instructions(
        'claude-code', clients['claude-code']['instructions'], cats['instructions'], retired['instructions']
    )


def _run_new(root: Path, cat: Path, *, dry_run: bool = False) -> bool:
    places = config_sync.Places(cat, root / 'state')
    return config_sync.run(places, dry_run=dry_run, kinds=('instructions',), within=root)


def _norm(path: Path) -> str | None:
    if not path.exists():
        return None
    return path.read_bytes().decode('utf-8').replace('\r\n', '\n')


@pytest.mark.parametrize(
    'case',
    [
        Case(
            'empty',
            None,
            {'a': (['claude-code'], '# Rule A\nKeep it clean.\n', [])},
            [],
            '[kinds]\ninstructions = false\n',
        ),
        Case(
            'hand-notes',
            'Top note\n\nBottom note\n',
            {'a': (['claude-code'], 'Rule A\n', []), 'b': (['claude-code'], 'Rule B\n', [])},
            [],
            '[kinds]\ninstructions = false\n',
        ),
        Case(
            'unmanaged-exact-copy',
            '# Rule A\nKeep it clean.\n',
            {'a': (['claude-code'], '# Rule A\nKeep it clean.\n', [])},
            [],
            '[kinds]\ninstructions = false\n',
        ),
        Case(
            'drifted',
            (
                'Header\n\n'
                '<!-- dotfiles-agents:begin (managed by agent-sync; edit catalog/instructions/ instead) -->\n'
                '<!-- instructions: a -->\nold body\n<!-- dotfiles-agents:end -->\n\nFooter\n'
            ),
            {'a': (['claude-code'], 'new body\n', [])},
            [],
            '[kinds]\ninstructions = false\n',
        ),
        Case(
            'partly-removed-and-retired',
            (
                'Header\n\n'
                '<!-- dotfiles-agents:begin (managed by agent-sync; edit catalog/instructions/ instead) -->\n'
                '<!-- instructions: a, b -->\nA\n\nB\n<!-- dotfiles-agents:end -->\n'
            ),
            {'a': (['claude-code'], 'A\n', []), 'b': (['claude-code'], 'B\n', [])},
            ['b'],
            '[kinds]\ninstructions = false\n',
        ),
        Case(
            'narrowed-profile',
            (
                '<!-- dotfiles-agents:begin (managed by agent-sync; edit catalog/instructions/ instead) -->\n'
                '<!-- instructions: a, p -->\nA\n\nP\n<!-- dotfiles-agents:end -->\n'
            ),
            {'a': (['claude-code'], 'A\n', []), 'p': (['claude-code'], 'P\n', ['personal'])},
            [],
            '[profile]\nexclude_tags = ["personal"]\n[kinds]\ninstructions = false\n',
        ),
        Case(
            'all-removed-unlinks-empty',
            (
                '<!-- dotfiles-agents:begin (managed by agent-sync; edit catalog/instructions/ instead) -->\n'
                '<!-- instructions: a -->\nA\n<!-- dotfiles-agents:end -->\n'
            ),
            {},
            [],
            '[kinds]\ninstructions = false\n',
        ),
    ],
    ids=lambda c: c.name,
)
def test_instructions_equivalence_with_engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: Case) -> None:
    old_root = tmp_path / f'{case.name}-old'
    new_root = tmp_path / f'{case.name}-new'
    old_cat = _write_catalog(old_root, instructions=case.items, retired=case.retired, local=case.local)
    new_cat = _write_catalog(new_root, instructions=case.items, retired=case.retired, local=case.local)
    old_target = old_root / 'home' / 'CLAUDE.md'
    new_target = new_root / 'home' / 'CLAUDE.md'
    if case.initial is not None:
        old_target.parent.mkdir(parents=True, exist_ok=True)
        new_target.parent.mkdir(parents=True, exist_ok=True)
        old_target.write_text(case.initial, encoding='utf-8', newline='\n')
        new_target.write_text(case.initial, encoding='utf-8', newline='\n')

    _run_old(monkeypatch, old_cat)
    _run_new(new_root, new_cat)

    assert _norm(new_target) == _norm(old_target)
    # Second apply changes nothing.
    assert _run_new(new_root, new_cat) is False
    assert _norm(new_target) == _norm(old_target)


def test_instructions_handover_and_engine_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cat = _write_catalog(
        tmp_path, instructions={'a': (['claude-code'], 'Rule A\n', [])}, local='[kinds]\ninstructions = true\n'
    )
    target = tmp_path / 'home' / 'CLAUDE.md'
    # With engine kind on, new tool writes nothing.
    assert _run_new(tmp_path, cat) is False
    assert not target.exists()

    # Engine writes the file; handing over adopts it with zero changes.
    assert _run_old(monkeypatch, cat) is True
    before = _norm(target)
    (cat / 'local.toml').write_text('[kinds]\ninstructions = false\n', encoding='utf-8')
    assert _run_new(tmp_path, cat, dry_run=True) is False
    assert _run_new(tmp_path, cat) is False
    assert _norm(target) == before
