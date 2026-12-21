"""Instructions: a managed markdown block inside each client's global instruction file."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .errors import CatalogError
from .files import read_text, write_atomic
from .ownership import Record, save_record
from .report import Diff, log_diff
from .source import Block, Source


__all__ = ['KIND', 'sync_instructions']

KIND = 'instructions'
BEGIN = '<!-- dotfiles-agents:begin (managed by agent-sync; edit catalog/instructions/ instead) -->'
END = '<!-- dotfiles-agents:end -->'
REGION = re.compile(re.escape(BEGIN) + r'.*?' + re.escape(END), re.DOTALL)
NAMES = re.compile(r'<!-- instructions: (.*?) -->', re.DOTALL)
BODY = re.compile(r'<!-- instructions: .*? -->\n(.*?)\n?' + re.escape(END), re.DOTALL)

log = logging.getLogger('agentkit')


@dataclass(frozen=True)
class Instruction:
    """One catalog instruction overlay."""

    name: str
    clients: frozenset[str]
    text: str


def _load(source: Source) -> tuple[Instruction, ...]:
    root = source.root / KIND
    retired = frozenset(source.retired(KIND))
    raws = [item for item in source.items(KIND) if source.wants(item)]
    for line in source.unsupported(KIND, KIND, raws):
        log.warning('config-sync: warning: %s', line)
    out: list[Instruction] = []
    for item in raws:
        md = root / f'{item["name"]}.md'
        if not md.is_file():
            raise CatalogError(f'instructions {item["name"]}: missing {md}')
        if item['name'] not in retired:
            out.append(Instruction(item['name'], frozenset(item.get('clients', [])), md.read_text(encoding='utf-8')))
    return tuple(out)


def _render_block(items: Mapping[str, str]) -> str:
    names = sorted(items)
    if not names:
        return ''
    body = '\n\n'.join(items[name].strip() for name in names)
    return f'{BEGIN}\n<!-- instructions: {", ".join(names)} -->\n{body}\n{END}'


def _parse_region(document: str) -> tuple[str | None, list[str], str]:
    match = REGION.search(document)
    if not match:
        return None, [], ''
    region = match.group(0)
    names_match = NAMES.search(region)
    names = [n.strip() for n in names_match.group(1).split(',') if n.strip()] if names_match else []
    body_match = BODY.search(region)
    return region, names, body_match.group(1) if body_match else ''


def _final_newline(text: str) -> str:
    stripped = text.rstrip('\n')
    return f'{stripped}\n' if stripped else ''


def _apply_block(document: str, block: str) -> str:
    """Replace the managed region with ``block``, preserving everything outside it.

    A file that is an exact unmanaged copy of the block body is wrapped in
    markers instead of gaining a second copy.
    """
    match = REGION.search(document)
    if match:
        head = document[: match.start()].rstrip('\n')
        tail = document[match.end() :].lstrip('\n')
        parts = [part for part in (head, block, tail) if part]
        return _final_newline('\n\n'.join(parts))
    if not block:
        return document
    body_match = BODY.search(block)
    block_text = body_match.group(1) if body_match else ''
    if document.strip() and document.strip() == block_text.strip():
        return _final_newline(block)
    body = document.rstrip('\n')
    return _final_newline(f'{body}\n\n{block}') if body else _final_newline(block)


def _sync_block(
    block: Block, items: tuple[Instruction, ...], record: Record, record_path: Path, *, dry_run: bool
) -> tuple[bool, Record]:
    desired = {item.name: item.text for item in items if block.client in item.clients}
    found = read_text(block.path)
    region, old_names, old_body = _parse_region(found.body)
    new_block = _render_block(desired)
    new_body = '\n\n'.join(desired[name].strip() for name in sorted(desired))

    added = tuple(sorted(set(desired) - set(old_names)))
    removed = tuple(sorted(set(old_names) - set(desired)))
    common = sorted(set(desired) & set(old_names))
    changed = tuple(common) if old_body != new_body else ()
    diff = Diff(added, changed, removed)
    dirty = diff.dirty or (bool(new_block) != bool(region))
    log_diff(log, block.client, KIND, block.path, diff, dry_run=dry_run)
    if dry_run:
        return dirty, record

    touched = tuple(sorted(set(desired) | set(old_names)))
    if dirty:
        save_record(record_path, record.starting(block.path, KIND, touched))
        updated = _apply_block(found.body, new_block)
        if updated:
            write_atomic(block.path, updated, newline=found.newline)
        elif block.path.exists():
            block.path.unlink()
    if dirty or not record.has_seen(block.path, KIND):
        record = record.finished(block.path, KIND, sorted(desired))
        save_record(record_path, record)
    return dirty, record


def sync_instructions(source: Source, record: Record, record_path: Path, *, dry_run: bool) -> tuple[bool, Record]:
    """Sync the managed instruction block for every selected client that declares one."""
    items = _load(source)
    dirty = False
    for block in source.blocks((KIND,)):
        changed, record = _sync_block(block, items, record, record_path, dry_run=dry_run)
        dirty |= changed
    return dirty, record
