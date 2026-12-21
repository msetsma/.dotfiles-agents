"""Offline tests for the per-kind switch in bin/agent_update.py.

Run with: uv run --with pytest pytest bin/tests/test_agent_update_kinds.py
"""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn

import pytest
from agentsync.common import build_context
from agentsync.kinds import ALL_ON, Switch, off_line
from agentsync.skillpacks import Pack


BIN = Path(__file__).resolve().parents[1]
PACK = Pack(name='p', repo='me/pack', ref='dist')


@pytest.fixture
def up(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location('agent_update', BIN / 'agent_update.py')
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules['agent_update'] = module  # @dataclass resolves its module by name
    spec.loader.exec_module(module)

    def no_real_run(cmd: Sequence[str], **kw: Any) -> NoReturn:
        raise AssertionError(f'test reached a real subprocess: {cmd}')

    monkeypatch.setattr(module.subprocess, 'run', no_real_run)
    monkeypatch.setattr(module, 'load_pack_targets', lambda local, ctx: [('p', Path('p.toml'), PACK, ('codex',))])
    return module


@pytest.mark.parametrize('argv', [['agent-update'], ['agent-update', '--apply']])
def test_update_off_checks_and_applies_nothing(
    argv: list[str], up: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, 'argv', argv)
    monkeypatch.setattr(up, 'load_local', lambda: {'kinds': {'update': False}})
    # Any check, apply step or re-sync would reach the subprocess guard above.
    assert up.main() == 0
    assert capsys.readouterr().out == off_line('agent-update', 'update') + '\n'


def test_update_stops_on_an_unknown_kind(
    up: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, 'argv', ['agent-update'])
    monkeypatch.setattr(up, 'load_local', lambda: {'kinds': {'updates': False}})
    with pytest.raises(SystemExit):
        up.main()
    assert "unknown kind 'updates'" in capsys.readouterr().err


def managers(up: ModuleType, switch: Switch) -> list[str]:
    return [server.manager for server in up.load_servers({}, build_context({}), switch)]


def test_skillpacks_off_keeps_packs_out_of_the_updater(up: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    assert managers(up, ALL_ON).count('skills') == 1
    assert capsys.readouterr().out == ''
    off = managers(up, Switch(off=frozenset({'skillpacks'})))
    assert 'skills' not in off
    assert len(off) == len(managers(up, ALL_ON)) - 1
    assert off_line('agent-update', 'skillpacks') in capsys.readouterr().out.splitlines()
