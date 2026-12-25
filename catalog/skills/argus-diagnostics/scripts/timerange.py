"""Local-time ranges shared by the argus-diagnostics scripts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING


if TYPE_CHECKING:
    import argparse


@dataclass(frozen=True)
class Range:
    """A half-open ``[start, end)`` range in Unix milliseconds."""

    start: int
    end: int

    @property
    def minutes(self) -> float:
        return (self.end - self.start) / 60_000

    def __contains__(self, ms: int) -> bool:
        return self.start <= ms < self.end


def parse_ms(text: str) -> int:
    """Read an ISO time; one without an offset is this computer's local time."""
    return round(datetime.fromisoformat(text).astimezone().timestamp() * 1000)


def parse_range(parser: argparse.ArgumentParser, start: str, end: str) -> Range:
    try:
        found = Range(parse_ms(start), parse_ms(end))
    except ValueError as error:
        parser.error(f'times must be ISO, like 2027-01-15T09:00: {error}')
    if found.end <= found.start:
        parser.error('the end must be after the start')
    return found


def local(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000).astimezone().strftime('%Y-%m-%d %H:%M:%S')
