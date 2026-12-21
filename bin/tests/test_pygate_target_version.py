"""Tests for bin/pygate/target_version.py and its use by the gate.

Run with: uv run --with pytest pytest bin/tests/test_pygate_target_version.py
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from pygate.target_version import target_version


BIN = Path(__file__).resolve().parents[1]
RUFF = shutil.which('ruff')
# UP046 (PEP 695 type parameters) only applies from Python 3.12 on.
GENERIC = "from typing import Generic, TypeVar\n\nT = TypeVar('T')\n\n\nclass Box(Generic[T]):\n    item: T\n"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8')
    return path


def project(folder: Path, requires: str) -> None:
    write(folder / 'pyproject.toml', f'[project]\nname = "a"\nversion = "0"\nrequires-python = "{requires}"\n')


@pytest.mark.parametrize(
    ('requires', 'expected'),
    [
        ('>=3.12', 'py312'),
        ('>= 3.13, <4', 'py313'),
        ('<3.15,>=3.13', 'py313'),
        ('~=3.12.1', 'py312'),
        ('==3.14.*', 'py314'),
        ('>=3.8,>=3.11', 'py311'),
        ('>=3.6', 'py37'),
        ('>=3.99', 'py315'),
        ('>=3', None),
        ('<3.14', None),
    ],
)
def test_lowest_supported_version(tmp_path: Path, requires: str, expected: str | None) -> None:
    project(tmp_path, requires)
    assert target_version(tmp_path, tmp_path, None) == expected


def test_nearest_project_that_declares_a_version_wins(tmp_path: Path) -> None:
    package = tmp_path / 'packages' / 'app'
    project(tmp_path, '>=3.12')
    write(package / 'pyproject.toml', '[project]\nname = "a"\n')
    assert target_version(package, tmp_path, None) == 'py312'
    project(package, '>=3.14')
    assert target_version(package, tmp_path, None) == 'py314'


def test_projects_above_the_scan_root_are_ignored(tmp_path: Path) -> None:
    project(tmp_path, '>=3.14')
    root = tmp_path / 'repo'
    root.mkdir()
    assert target_version(root, root, None) is None


@pytest.mark.parametrize('text', ['target-version = "py311"\n', 'extend = "../base.toml"\n', 'not toml ['])
def test_a_config_that_may_set_the_version_is_left_alone(tmp_path: Path, text: str) -> None:
    project(tmp_path, '>=3.14')
    assert target_version(tmp_path, tmp_path, write(tmp_path / 'ruff.toml', text)) is None


def test_a_pyproject_config_is_left_to_ruff(tmp_path: Path) -> None:
    project(tmp_path, '>=3.14')
    assert target_version(tmp_path, tmp_path, tmp_path / 'pyproject.toml') is None


def test_an_invalid_pyproject_is_ignored(tmp_path: Path) -> None:
    write(tmp_path / 'pyproject.toml', 'not toml [')
    assert target_version(tmp_path, tmp_path, None) is None


@pytest.mark.skipif(RUFF is None, reason='needs ruff on PATH')
@pytest.mark.parametrize(('requires', 'found'), [('>=3.12', True), ('>=3.11', False)])
def test_the_gate_checks_against_the_project_version(tmp_path: Path, requires: str, found: bool) -> None:
    config = write(tmp_path / 'global' / 'ruff.toml', '[lint]\nselect = ["UP046"]\n')
    root = tmp_path / 'repo'
    project(root, requires)
    path = write(root / 'box.py', GENERIC)
    args = [str(path), str(root), str(root), '--phase', 'edit', '--ruff', str(RUFF), '--config', str(config)]
    result = subprocess.run(
        [sys.executable, str(BIN / 'python_gate.py'), *args],
        capture_output=True,
        text=True,
        encoding='utf-8',
        check=False,
    )
    assert result.returncode == int(found), result.stderr
    assert ('UP046' in result.stdout) is found
