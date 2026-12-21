#!/usr/bin/env python3
"""skill-sync - place catalog skills and skill packs into each client's skills folder.

The replacement for the ``skills`` and ``skillpacks`` kinds of ``agent-sync``.
A catalog skill is linked into each client that lists it. A pack is cloned once
into a cache and its skills are copied into each client (Antigravity skips a
linked skill). What it wrote is kept in an ownership record, so a skill that
leaves the catalog, the profile or the pack's branch is removed, and nothing
else in a skills folder is touched.

It acts on a kind only once ``catalog/local.toml`` hands that kind over::

    [kinds]
    skills = false
    skillpacks = false

Until then a real run skips the kind and a dry run shows what it would do. A dry
run never touches a client folder or the record; it may clone a pack into the
cache, since it cannot show a pack it has not read.

Usage
-----
  skill-sync                 apply
  skill-sync --dry-run       show changes, write nothing
  skill-sync --update        fetch each pack's branch again first
  skill-sync --within DIR    refuse to run unless every folder it uses is under DIR
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


# Sibling package, importable even when the script dir is not on sys.path (-P).
sys.path.insert(0, str(Path(__file__).resolve().parent))
from skillsync import packs, reconcile
from agentkit.source import Block
from skillsync.catalog import KINDS, Catalog, load_catalog
from skillsync.errors import PackError, SkillSyncError
from agentkit.ownership import Record, load_record, save_record
from skillsync.reconcile import COPY, LINK, Job, Plan


__all__ = ['Places', 'build_jobs', 'main', 'run']

log = logging.getLogger('skillsync')


@dataclass(frozen=True)
class Places:
    """The folders a run reads and writes besides the client folders."""

    catalog: Path
    state: Path
    legacy_lock: Path
    locate: packs.Locate = packs.github_url

    @property
    def record(self) -> Path:
        return self.state / 'skills-owned.json'

    @classmethod
    def default(cls) -> Places:
        xdg = os.environ.get('XDG_STATE_HOME')
        state = Path(xdg) if xdg else Path.home() / '.local' / 'state'
        lock = Path(xdg) / 'skills' / '.skill-lock.json' if xdg else Path.home() / '.agents' / '.skill-lock.json'
        return cls(Path(__file__).resolve().parent.parent / 'catalog', state / 'dotfiles-agents', lock)


def _pack_sources(catalog: Catalog, blocks: Sequence[Block], places: Places, *, update: bool) -> dict[str, dict]:
    """Pack name -> its skills. A pack is fetched when the cache lacks it or ``update`` asks."""
    wanted = [p for p in catalog.packs if any(b.kind == 'skillpacks' and b.client in p.clients for b in blocks)]
    found: dict[str, dict[str, Path]] = {}
    for pack in wanted:
        cache = places.state / 'packs' / pack.name
        try:
            found[pack.name] = packs.fetch_pack(pack, cache, places.locate) if update else packs.pack_skills(cache)
            found[pack.name] = found[pack.name] or packs.fetch_pack(pack, cache, places.locate)
        except PackError as exc:
            log.warning('skill-sync: warning: %s; its skills are left as they are', exc)
    return found


def _block_jobs(block: Block, catalog: Catalog, places: Places, sources: dict, record: Record) -> list[Job]:
    if block.kind == 'skills':
        wanted = {skill.name: skill.source for skill in catalog.skills_for(block.client)}
        return [Job(block.client, block.kind, block.path, 'skills', LINK, wanted)]
    jobs = []
    for pack in catalog.packs_for(block.client):
        group = f'pack:{pack.name}'
        first = not record.has_seen(block.path, group)
        adopted = packs.legacy_names(pack, places.legacy_lock) if first else frozenset()
        if pack.name in sources:
            jobs.append(Job(block.client, block.kind, block.path, group, COPY, sources[pack.name], adopted))
    return jobs


def build_jobs(catalog: Catalog, kinds: frozenset[str], places: Places, record: Record, *, update: bool) -> list[Job]:
    """Every (client folder, group) of ``kinds`` this machine's profile asks for."""
    blocks = [block for block in catalog.blocks if block.kind in kinds]
    sources = _pack_sources(catalog, blocks, places, update=update)
    return [job for block in blocks for job in _block_jobs(block, catalog, places, sources, record)]


def _check_within(root: Path, catalog: Catalog, places: Places) -> None:
    used = [places.state, places.legacy_lock, *(block.path for block in catalog.blocks)]
    outside = [str(path) for path in used if not path.resolve().is_relative_to(root.resolve())]
    if outside:
        raise SkillSyncError(f'--within {root}: these are outside it: {", ".join(outside)}')


def _apply_all(plans: Sequence[Plan], record: Record, places: Places) -> None:
    for found in (p for p in plans if p.dirty or not record.has_seen(p.job.base, p.job.group)):
        save_record(places.record, record.starting(found.job.base, found.job.group, found.touched))
        record = reconcile.apply(found, record)
        save_record(places.record, record)


def run(places: Places, *, dry_run: bool, update: bool = False, within: Path | None = None) -> bool:
    """One run; True when something changed or would change."""
    catalog = load_catalog(places.catalog)
    if within is not None:
        _check_within(within, catalog, places)
    record = load_record(places.record)
    if record.pending:
        log.info('skill-sync: the last run was interrupted; finishing it')
    held = catalog.engine_owns & {block.kind for block in catalog.blocks}
    for kind in sorted(held):
        note = 'preview only' if dry_run else 'skipped'
        log.info('%s: agent-sync still manages this kind (%s); hand it over with [kinds] %s = false', kind, note, kind)
    kinds = frozenset(KINDS) if dry_run else frozenset(KINDS) - held
    live = build_jobs(catalog, kinds, places, record, update=update and not dry_run)
    plans = [reconcile.plan(job, record, catalog.skills_root) for job in live]
    reconcile.report(plans, dry_run=dry_run)
    if not dry_run:
        _apply_all(plans, record, places)
    return any(found.dirty for found in plans)


def _guarded(args: argparse.Namespace) -> tuple[str, bool]:
    """``(error message, dirty)``: the message is empty when the run went through."""
    try:
        return '', run(Places.default(), dry_run=args.dry_run, update=args.update, within=args.within)
    except SkillSyncError as exc:
        return str(exc), False


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Place catalog skills and skill packs into client folders.')
    ap.add_argument('--dry-run', action='store_true', help='show changes, write nothing')
    ap.add_argument('--update', action='store_true', help="fetch each pack's branch again first")
    ap.add_argument('--within', type=Path, help='refuse to run unless every folder used is under this one')
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(message)s', stream=sys.stdout)
    failure, dirty = _guarded(args)
    if failure:
        log.error('skill-sync: error: %s', failure)
        return 1
    log.info('')
    log.info('dry-run complete - nothing written' if args.dry_run else 'done' if dirty else 'already in sync')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
