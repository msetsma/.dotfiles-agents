"""Output and repeat sync tests for the instructions replacement."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import config_sync
import pytest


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
def test_instructions_output(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: Case) -> None:
    new_root = tmp_path / f'{case.name}-new'
    new_cat = _write_catalog(new_root, instructions=case.items, retired=case.retired, local=case.local)
    new_target = new_root / 'home' / 'CLAUDE.md'
    if case.initial is not None:
        new_target.parent.mkdir(parents=True, exist_ok=True)
        new_target.write_text(case.initial, encoding='utf-8', newline='\n')

    expected = json.loads(Path(__file__).with_name('instruction_outputs.json').read_text(encoding='utf-8'))
    _run_new(new_root, new_cat)

    assert _norm(new_target) == expected[case.name]
    # Second apply changes nothing.
    assert _run_new(new_root, new_cat) is False
    assert _norm(new_target) == expected[case.name]


def test_instructions_fresh_install_and_repeat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cat = _write_catalog(
        tmp_path, instructions={'a': (['claude-code'], 'Rule A\n', [])}, local='[kinds]\ninstructions = true\n'
    )
    target = tmp_path / 'home' / 'CLAUDE.md'
    (cat / 'local.toml').unlink()
    assert _run_new(tmp_path, cat)
    before = _norm(target)
    (cat / 'local.toml').write_text('[kinds]\ninstructions = false\n', encoding='utf-8')
    assert _run_new(tmp_path, cat, dry_run=True) is False
    assert _run_new(tmp_path, cat) is False
    assert _norm(target) == before
