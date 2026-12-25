"""Summarize what coding agents ran in a time range, from their transcripts.

    python agent_activity.py 2027-01-15T09:30 2027-01-15T10:30 --compare 2027-01-15T07:00 2027-01-15T08:00

Reads Claude Code and Codex transcripts. Commands are redacted before printing.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from redact import redact
from timerange import Range, local, parse_range


if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Sequence

    type Parser = Callable[[dict[str, Any], str], Iterator[Call]]

CLAUDE = Path.home() / '.claude/projects'
CODEX = Path.home() / '.codex/sessions'
_HEREDOC = re.compile(r'<<-?\s*[\'"]?(\w+)[\'"]?.*?(?:^\s*\1\s*$|\Z)', re.DOTALL | re.MULTILINE)
_QUOTED = re.compile(r'"(?:\\.|[^"\\])*"|\'[^\']*\'')
_PROGRAM = re.compile(r'^[A-Za-z][\w.+-]*$')
# Shell words that come before a program, and those that start no program.
_BEFORE = frozenset(['do', 'then', 'else', 'if', 'while', 'until'])
_SHELL = frozenset(
    [
        'cd',
        'echo',
        'printf',
        'done',
        'fi',
        'for',
        'in',
        'case',
        'esac',
        'true',
        'false',
        'set',
        'export',
        'test',
        'read',
        'sleep',
        'local',
        'function',
        'return',
        'exit',
    ]
)


@dataclass(frozen=True)
class Call:
    """One tool call. ``id`` is unique, though transcripts often repeat a call."""

    id: str
    ts: int
    session: str
    where: str
    tool: str
    command: str


def _ms(stamp: str) -> int:
    return round(datetime.fromisoformat(stamp).timestamp() * 1000)


def _where(cwd: str) -> str:
    return '/'.join(Path(cwd).parts[-2:]) if cwd else '(unknown)'


def claude_calls(entry: dict[str, Any], _: str) -> Iterator[Call]:
    message = entry.get('message')
    content = message.get('content') if isinstance(message, dict) else None
    for part in content if isinstance(content, list) else ():
        if isinstance(part, dict) and part.get('type') == 'tool_use':
            command = str(part['input'].get('command') or '')
            session = str(entry.get('sessionId', ''))
            yield Call(
                part['id'], _ms(entry['timestamp']), session, _where(entry.get('cwd', '')), part['name'], command
            )


def codex_calls(entry: dict[str, Any], session: str) -> Iterator[Call]:
    payload = entry.get('payload')
    if isinstance(payload, dict) and payload.get('type') in {'function_call', 'custom_tool_call'}:
        command = str(payload.get('arguments') or payload.get('input') or '')
        yield Call(payload['call_id'], _ms(entry['timestamp']), session, 'codex', str(payload.get('name')), command)


def read_calls(wanted: Sequence[Range]) -> list[Call]:
    """Every distinct tool call in the ranges, oldest first."""
    oldest = min(r.start for r in wanted) / 1000
    calls: dict[str, Call] = {}
    for root, marker, parse in ((CLAUDE, '"tool_use"', claude_calls), (CODEX, '_call"', codex_calls)):
        for path in root.rglob('*.jsonl'):
            if path.stat().st_mtime < oldest:
                continue
            with path.open(encoding='utf-8', errors='replace') as lines:
                for call in _parse(lines, marker, parse, path.stem):
                    if any(call.ts in r for r in wanted):
                        calls.setdefault(call.id, call)
    return sorted(calls.values(), key=lambda call: call.ts)


def _parse(lines: Iterable[str], marker: str, parse: Parser, session: str) -> Iterator[Call]:
    for line in lines:
        if marker not in line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue  # the last line of a transcript still being written
        if 'timestamp' in entry:  # copies in workflow journals have none
            yield from parse(entry, session)


def programs(command: str) -> frozenset[str]:
    """The programs a shell command starts, ignoring heredocs and quoted text."""
    bare = _QUOTED.sub('""', _HEREDOC.sub('', command))
    found = set()
    for segment in re.split(r'&&|\|\|?|;|\n|\$\(|`|\(', bare):
        words = [word for word in segment.split() if '=' not in word]
        while words and words[0] in _BEFORE:
            words = words[1:]
        name = words[0].replace('\\', '/').rsplit('/', 1)[-1].lower().removesuffix('.exe') if words else ''
        if _PROGRAM.match(name) and name not in _SHELL:
            found.add(name)
    return frozenset(found)


def summarize(calls: Sequence[Call], wanted: Range, samples: int) -> str:
    per_minute = len(calls) / wanted.minutes
    used = Counter(name for call in calls for name in programs(call.command))
    places = Counter(call.where for call in calls)
    lines = [
        f'{local(wanted.start)} to {local(wanted.end)} local time',
        f'  {len(calls)} distinct tool calls, {per_minute:.1f} a minute, {len({c.session for c in calls})} sessions (subagents count with their parent)',
        '  where: ' + ', '.join(f'{name} {count}' for name, count in places.most_common(8)),
        '  calls that ran: ' + ', '.join(f'{name} {count}' for name, count in used.most_common(15)),
    ]
    commands = [call for call in calls if call.command]
    step = max(1, len(commands) // samples) if samples else 1
    shown = commands[::step][:samples]
    return '\n'.join(
        lines + [f'  {local(c.ts)[11:]} [{c.where}] {" ".join(redact(c.command).split())[:160]}' for c in shown]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description='What coding agents ran in a time range (local times).')
    parser.add_argument('start')
    parser.add_argument('end')
    parser.add_argument('--compare', nargs=2, metavar=('START', 'END'), help='a calm range to compare the rate with')
    parser.add_argument('--samples', type=int, default=8, help='redacted example commands to print')
    args = parser.parse_args()
    heavy = parse_range(parser, args.start, args.end)
    calm = parse_range(parser, *args.compare) if args.compare else None
    calls = read_calls([heavy, calm] if calm else [heavy])
    sys.stdout.write(summarize([c for c in calls if c.ts in heavy], heavy, args.samples) + '\n')
    if calm:
        sys.stdout.write('compared with\n' + summarize([c for c in calls if c.ts in calm], calm, 0) + '\n')
    return 0


if __name__ == '__main__':
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main())
