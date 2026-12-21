"""The Python version ruff should assume for a file: the project's requires-python.

Ruff reads requires-python itself when it discovers its config, but not when it
gets a ruff.toml through `--config`, which is how the gate runs it. Without a
version ruff falls back to its own default, so the gate passes one explicitly.
"""

import re
import tomllib
from collections.abc import Mapping
from pathlib import Path


__all__ = ['target_version']

# The Python 3 minor versions that ruff accepts as a target.
OLDEST_MINOR, NEWEST_MINOR = 7, 15

LOWER_BOUND = re.compile(r'(?:>=|~=|==|>)\s*3\.(\d+)')


def _read_toml(path: Path) -> Mapping[str, object] | None:
    """The parsed file, or None when it is missing or invalid."""
    try:
        return tomllib.loads(path.read_text(encoding='utf-8'))
    except OSError, UnicodeDecodeError, tomllib.TOMLDecodeError:
        return None


def _leaves_version_open(config: Path) -> bool:
    """False when the config may set a version, or when ruff infers one from it (pyproject.toml)."""
    if config.name == 'pyproject.toml':
        return False
    settings = _read_toml(config)
    return settings is not None and 'target-version' not in settings and 'extend' not in settings


def _lowest_minor(pyproject: Path) -> int | None:
    project = (_read_toml(pyproject) or {}).get('project')
    requires = project.get('requires-python') if isinstance(project, dict) else None
    if not isinstance(requires, str):
        return None
    return max((int(minor) for minor in LOWER_BOUND.findall(requires)), default=None)


def target_version(package: Path, root: Path, config: Path | None) -> str | None:
    """Ruff's `--target-version` for a package, or None to leave the choice to ruff.

    The nearest pyproject.toml with a requires-python wins, from `package` up to `root`.
    """
    if config is not None and not _leaves_version_open(config):
        return None
    for folder in (package, *package.parents):
        if not folder.is_relative_to(root):
            break
        minor = _lowest_minor(folder / 'pyproject.toml')
        if minor is not None:
            return f'py3{min(max(minor, OLDEST_MINOR), NEWEST_MINOR)}'
    return None
