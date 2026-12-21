"""Pure text helpers for the update checker: output lines and version tags."""

from __future__ import annotations

import re


__all__ = ['first_line', 'last_line', 'latest_tag']


def first_line(text: str) -> str:
    lines = text.strip().splitlines()
    return lines[0] if lines else ''


def last_line(text: str) -> str:
    lines = text.strip().splitlines()
    return lines[-1] if lines else ''


def verkey(tag: str) -> list[int]:
    return [int(n) for n in re.findall(r'\d+', tag)] or [0]


def latest_tag(listing: str) -> str | None:
    """Highest version-looking tag in ``git ls-remote --tags --refs`` output."""
    tags = [line.rsplit('/', 1)[-1] for line in listing.splitlines() if line.strip() and re.search(r'\d', line)]
    return max(tags, key=verkey) if tags else None
