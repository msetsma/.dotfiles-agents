"""Uniform diff reporting and JSONC warnings for the config sync tools."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path


__all__ = ['Diff', 'log_diff', 'warn_commented']


@dataclass(frozen=True)
class Diff:
    """Sorted names added, changed, or removed in one target."""

    added: tuple[str, ...] = ()
    changed: tuple[str, ...] = ()
    removed: tuple[str, ...] = ()

    @property
    def dirty(self) -> bool:
        return bool(self.added or self.changed or self.removed)


def log_diff(log: logging.Logger, client: str, kind: str, target: Path, diff: Diff, *, dry_run: bool) -> bool:
    """Log one client target's diff and return True when anything changes."""
    label = 'dry-run' if dry_run else 'apply'
    log.info('[%s] %s: %s  (%s)', client, kind, target, label)
    if not diff.dirty:
        log.info('  no changes')
        return False
    for name in diff.added:
        log.info('  + %s', name)
    for name in diff.changed:
        log.info('  ~ %s', name)
    for name in diff.removed:
        log.info('  - %s', name)
    return True


def warn_commented(log: logging.Logger, target: Path, *, dry_run: bool) -> None:
    """Warn that ``target`` holds JSONC comments and will not be rewritten."""
    if dry_run:
        log.warning('%s has comments that a rewrite would destroy; a real sync will not write it.', target)
        return
    log.warning('%s has comments that a rewrite would destroy; not writing it. Apply the changes by hand.', target)
