"""The ownership record: every link and copy skill-sync wrote, per client folder.

A copy carries no mark of who made it, so removal needs a list. The record is one
JSON file outside the client folders. It is written whole to a temporary file and
moved into place, so a reader sees the old record or the new one, never half of
one. Before a run touches a folder it writes the names it is about to touch as
``pending``; a run that dies leaves them there, and the next run treats them as
its own and finishes the job.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path

from .errors import RecordError


__all__ = ['Record', 'load_record', 'save_record']

VERSION = 1
# (folder, group, name): group is "skills" or "pack:<name>".
type Key = tuple[str, str, str]


def folder_key(base: Path) -> str:
    return os.path.normcase(str(base.absolute()))


@dataclass(frozen=True)
class Record:
    """What skill-sync owns. ``seen`` holds each (folder, group) a run has finished once."""

    owned: frozenset[Key] = frozenset()
    pending: frozenset[Key] = frozenset()
    seen: frozenset[tuple[str, str]] = field(default_factory=frozenset)

    def names(self, base: Path, group: str) -> frozenset[str]:
        """Names owned in ``base`` for ``group``, with those an interrupted run was writing."""
        at = (folder_key(base), group)
        return frozenset(name for *where, name in self.owned | self.pending if tuple(where) == at)

    def has_seen(self, base: Path, group: str) -> bool:
        return (folder_key(base), group) in self.seen

    def starting(self, base: Path, group: str, names: Iterable[str]) -> Record:
        """The record to save before touching ``names``."""
        return replace(self, pending=self.pending | {(folder_key(base), group, n) for n in names})

    def finished(self, base: Path, group: str, names: Iterable[str]) -> Record:
        """The record after a run: ``group`` owns exactly ``names`` in ``base``."""
        at = (folder_key(base), group)
        others = {key for key in self.owned if key[:2] != at}
        return Record(
            owned=frozenset(others | {(*at, name) for name in names}),
            pending=frozenset(key for key in self.pending if key[:2] != at),
            seen=self.seen | {at},
        )


def load_record(path: Path) -> Record:
    """The record at ``path``; an empty one when there is no file yet."""
    if not path.exists():
        return Record()
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
        if doc['version'] != VERSION:
            raise RecordError(f'{path}: version {doc["version"]!r} is not {VERSION}')
        return Record(
            owned=frozenset(_keys(doc['owned'])),
            pending=frozenset(_keys(doc['pending'])),
            seen=frozenset((folder, group) for folder, group in doc['seen']),
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RecordError(f'{path}: cannot read the ownership record: {exc}') from exc


def _keys(doc: Mapping[str, Mapping[str, list[str]]]) -> list[Key]:
    return [
        (folder, group, name) for folder, groups in doc.items() for group, names in groups.items() for name in names
    ]


def _nested(keys: Iterable[Key]) -> dict[str, dict[str, list[str]]]:
    ordered = sorted(keys)
    return {
        folder: {g: [n for f, g2, n in ordered if (f, g2) == (folder, g)] for f, g, _ in ordered if f == folder}
        for folder, _, _ in ordered
    }


def save_record(path: Path, record: Record) -> None:
    """Write ``record`` to ``path`` atomically."""
    doc = {
        'version': VERSION,
        'owned': _nested(record.owned),
        'pending': _nested(record.pending),
        'seen': sorted(record.seen),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + '.partial')
    with open(partial, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(json.dumps(doc, indent=2) + '\n')
        fh.flush()
        os.fsync(fh.fileno())
    Path(partial).replace(path)
