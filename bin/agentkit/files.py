"""Reading and writing files: TOML sources, client text and JSON, and the atomic write.

A client file is read as text with its line ending remembered, so a rewrite keeps
the ending the file had (the old engine wrote the platform's). A write goes to a
sibling file that is moved into place, through a link when the target is one, and
keeps the target's mode, so a config holding a token stays as private as it was.
"""

from __future__ import annotations

import json
import os
import stat
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonc import has_comments, loads_jsonc

from .errors import CatalogError, TargetError


__all__ = ['JsonFile', 'TextFile', 'dump_json', 'read_json', 'read_text', 'read_toml', 'write_atomic']

PARTIAL = '.partial'


@dataclass(frozen=True)
class TextFile:
    """A client file's text with ``\\n`` line endings, and the ending it had on disk."""

    body: str = ''
    newline: str = '\n'
    exists: bool = False


@dataclass(frozen=True)
class JsonFile:
    """A client's JSON or JSONC config: the parsed object and whether it holds comments."""

    doc: dict[str, Any]
    commented: bool
    newline: str


def read_toml(path: Path) -> dict[str, Any]:
    try:
        with open(path, 'rb') as fh:
            return tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise CatalogError(f'{path}: cannot read: {exc}') from exc


def read_text(path: Path) -> TextFile:
    """The file at ``path``; an empty one when there is no file."""
    if not path.exists():
        return TextFile()
    try:
        raw = path.read_bytes().decode('utf-8')
    except (OSError, UnicodeDecodeError) as exc:
        raise TargetError(f'{path}: cannot read: {exc}') from exc
    return TextFile(raw.replace('\r\n', '\n'), '\r\n' if '\r\n' in raw else '\n', exists=True)


def read_json(path: Path) -> JsonFile:
    """A JSON or JSONC config; a missing or blank file is an empty object."""
    found = read_text(path)
    if not found.body.strip():
        return JsonFile({}, commented=False, newline='\n')
    try:
        doc = loads_jsonc(found.body)
    except json.JSONDecodeError as exc:
        raise TargetError(f'{path}: not valid JSON/JSONC: {exc}') from exc
    if not isinstance(doc, dict):
        raise TargetError(f'{path}: expected a JSON object at the top level')
    return JsonFile(doc, has_comments(found.body), found.newline)


def dump_json(doc: dict[str, Any]) -> str:
    """The text every JSON target is written as: what the old engine wrote."""
    return json.dumps(doc, indent=2, ensure_ascii=False) + '\n'


def write_atomic(path: Path, text: str, newline: str = '\n') -> None:
    """Replace ``path`` with ``text`` in one move; a reader sees the old file or the new one."""
    real = Path(os.path.realpath(path))
    real.parent.mkdir(parents=True, exist_ok=True)
    partial = real.with_name(real.name + PARTIAL)
    with open(partial, 'w', encoding='utf-8', newline=newline) as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    if real.exists():
        partial.chmod(stat.S_IMODE(real.stat().st_mode))
    partial.replace(real)
