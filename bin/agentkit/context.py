"""This machine's values: the ``${VARS}`` and command paths catalog entries refer to.

``catalog/paths.toml`` holds the Mac's; ``catalog/local.toml`` overrides them per
machine. A ``${NAME}`` that is not one of these is left as written: it is a
reference the client resolves when it starts the server (``${GITHUB_TOKEN}``).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .files import read_toml


__all__ = ['ENV_REF', 'Context', 'expand', 'load_context', 'split_command']

ENV_REF = re.compile(r'\$\{([A-Za-z0-9_]+)\}')


def _expand_str(value: str, known: Mapping[str, Any]) -> str:
    # Forward slashes even on Windows: these land in bash hook commands.
    text = Path(value).expanduser().as_posix() if value.startswith('~') else value
    return ENV_REF.sub(lambda m: known[m[1]] if isinstance(known.get(m[1]), str) else m[0], text)


def expand(value: Any, known: Mapping[str, Any]) -> Any:
    """``value`` with ``~`` and known ``${VARS}`` filled in, through lists and tables."""
    if isinstance(value, str):
        return _expand_str(value, known)
    if isinstance(value, list):
        return [expand(item, known) for item in value]
    if isinstance(value, Mapping):
        return {key: expand(item, known) for key, item in value.items()}
    return value


@dataclass(frozen=True)
class Context:
    """The variables and the ``[commands]`` table of one machine."""

    vars: Mapping[str, Any]
    commands: Mapping[str, Any]

    def expand(self, value: Any) -> Any:
        return expand(value, self.vars)

    def command(self, name: str) -> tuple[str, list[str]]:
        """A command name as ``(executable, leading arguments)``; a list in ``[commands]`` gives both."""
        found = self.commands.get(name, name)
        return split_command(found)


def load_context(catalog: Path, local: Mapping[str, Any]) -> Context:
    """The context of ``catalog``, in the order the old engine built it.

    ``paths.toml`` commands see only ``paths.toml`` variables; ``local.toml``
    commands see the local ones too.
    """
    paths = read_toml(catalog / 'paths.toml')
    home = {'HOME': Path.home().as_posix()}
    shared = {**home, **expand(paths.get('vars', {}), home)}
    commands = expand(paths.get('commands', {}), shared)
    full = {**shared, **expand(local.get('vars', {}), shared)}
    return Context(full, {**commands, **expand(local.get('commands', {}), full)})


def split_command(command: str | list[str]) -> tuple[str, list[str]]:
    """A command may be a list (``["cmd", "/c", "npx"]``): head + args prefix."""
    if isinstance(command, str):
        return command, []
    return command[0], list(command[1:])
