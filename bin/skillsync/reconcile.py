"""Make one client folder hold what the catalog wants, touching only what is ours.

Ours means: named in the ownership record, a link into ``catalog/skills`` (the old
engine's rule, which lets this adopt what the engine linked), or, the first time
a pack meets a folder, a copy the ``skills`` CLI recorded for that pack.
Everything else in the folder is left alone, and a wanted name that is taken by
something that is not ours is reported, not overwritten.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from agentkit.ownership import Record

from . import tree


__all__ = ['COPY', 'LINK', 'Job', 'Plan', 'apply', 'plan', 'report']

log = logging.getLogger(__name__)

LINK = 'link'
COPY = 'copy'


@dataclass(frozen=True)
class Job:
    """One group of skills for one client folder: where each comes from, and how it is placed."""

    client: str
    kind: str
    base: Path
    group: str
    mode: str
    sources: Mapping[str, Path]
    adopted: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Plan:
    """What a job would do, each a sorted tuple of skill names."""

    job: Job
    add: tuple[str, ...]
    change: tuple[str, ...]
    remove: tuple[str, ...]
    blocked: tuple[str, ...]
    keep: tuple[str, ...]

    @property
    def dirty(self) -> bool:
        return bool(self.add or self.change or self.remove)

    @property
    def touched(self) -> tuple[str, ...]:
        return (*self.add, *self.change, *self.remove)


def _matches(job: Job, name: str) -> bool:
    path, source = job.base / name, job.sources[name]
    return tree.resolves_to(path, source) if job.mode == LINK else tree.same_copy(path, source)


def _exists(path: Path) -> bool:
    return tree.is_link(path) or path.exists()


def _ours(job: Job, record: Record, catalog_root: Path) -> frozenset[str]:
    """The names in the job's folder that this job may change or remove."""
    owned = record.names(job.base, job.group) | job.adopted
    if job.mode != LINK or not job.base.is_dir():
        return owned
    return owned | {entry.name for entry in job.base.iterdir() if tree.points_into(entry, catalog_root)}


def _removable(job: Job, name: str) -> bool:
    """An owned name is only removed while it is still the kind of thing this job writes."""
    path = job.base / name
    return tree.is_link(path) if job.mode == LINK else _exists(path)


def plan(job: Job, record: Record, catalog_root: Path) -> Plan:
    """Compare the job's folder with what it wants."""
    ours = _ours(job, record, catalog_root)
    present = {name for name in job.sources if _exists(job.base / name)}
    good = {name for name in present if _matches(job, name)}
    return Plan(
        job=job,
        add=tuple(sorted(job.sources.keys() - present)),
        change=tuple(sorted((present - good) & ours)),
        remove=tuple(sorted(n for n in ours - job.sources.keys() if _removable(job, n))),
        blocked=tuple(sorted(present - good - ours)),
        keep=tuple(sorted(good)),
    )


def report(plans: Iterable[Plan], *, dry_run: bool) -> None:
    """One block per client folder and kind, in the old engine's format."""
    grouped: dict[tuple[str, str, Path], list[Plan]] = {}
    for found in plans:
        grouped.setdefault((found.job.client, found.job.kind, found.job.base), []).append(found)
    for (client, kind, base), found in grouped.items():
        log.info('[%s] %s: %s  (%s)', client, kind, base, 'dry-run' if dry_run else 'apply')
        marks = (('+', 'add'), ('~', 'change'), ('-', 'remove'))
        lines = [f'  {mark} {name}' for mark, part in marks for p in found for name in getattr(p, part)]
        for line in lines or ['  no changes']:
            log.info(line)
        for name in (name for p in found for name in p.blocked):
            log.warning('  ! %s: exists and is not ours; left alone', name)


def apply(found: Plan, record: Record) -> Record:
    """Carry out a plan; the record it leaves. The caller saves the record before and after."""
    job = found.job
    tree.sweep(job.base)
    for name in found.remove:
        tree.remove(job.base / name)
    write = tree.write_link if job.mode == LINK else tree.write_copy
    for name in (*found.add, *found.change):
        write(job.base / name, job.sources[name])
    return record.finished(job.base, job.group, (*found.keep, *found.add, *found.change))
