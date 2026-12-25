"""Find the stretches of heavy CPU in Argus's recorded history.

    python argus_history.py 2027-01-15T06:00 2027-01-15T18:00 --program MsMpEng.exe

The fallback for what Argus's MCP server cannot answer. It reads a temporary
copy of the history with ``reader/``, which cargo builds on the first run.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import groupby, pairwise
from pathlib import Path
from typing import TYPE_CHECKING

from timerange import Range, local, parse_range


if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping, Sequence

LOCAL = Path(os.environ.get('LOCALAPPDATA', Path.home() / 'AppData/Local'))
HISTORY = LOCAL / 'dev.argus.taskmanager/history'
CACHE = LOCAL / 'argus-diagnostics'
ARGUS = Path(os.environ.get('ARGUS_EXE', r'C:\Program Files\Argus\argus.exe'))
READER = Path(__file__).resolve().parent.parent / 'reader'
BLOCK_MS = 5 * 60_000
# Heavy blocks this close together are one stretch.
JOIN_MS = 15 * 60_000
# Percent of the whole machine that counts as maxed out.
FULL = 95


@dataclass(frozen=True)
class Frame:
    """One recorded moment. CPU is percent of the whole machine."""

    ts: int
    cpu: float
    programs: Mapping[str, float]
    counts: Mapping[str, int]

    def use(self, program: str | None) -> float:
        return self.cpu if program is None else self.programs.get(program.lower(), 0.0)


@dataclass(frozen=True)
class Block:
    start: int
    frames: tuple[Frame, ...]


def parse_frame(line: str) -> Frame:
    raw = json.loads(line)
    programs: Counter[str] = Counter()
    for process in raw['processes']:
        programs[process['name'].lower()] += process['cpu']
    counts = {program['name'].lower(): program['count'] for program in raw['programs']}
    return Frame(raw['ts'], raw['system'].get('cpu') or 0.0, programs, counts)


def blocks(frames: Iterable[Frame]) -> list[Block]:
    return [Block(key * BLOCK_MS, tuple(group)) for key, group in groupby(frames, lambda f: f.ts // BLOCK_MS)]


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def stretches(found: Sequence[Block], program: str | None, above: float) -> list[tuple[Block, ...]]:
    """Group blocks whose average use is over ``above``, joining near neighbours."""
    heavy = [block for block in found if mean([f.use(program) for f in block.frames]) > above]
    cuts = [i for i, (a, b) in enumerate(pairwise(heavy), 1) if b.start - a.start > JOIN_MS]
    return [tuple(heavy[a:b]) for a, b in pairwise([0, *cuts, len(heavy)]) if a < b]


def argus_version() -> str:
    command = f"(Get-Item -LiteralPath '{ARGUS}').VersionInfo.ProductVersion"
    shell = shutil.which('pwsh') or shutil.which('powershell') or 'powershell'
    done = subprocess.run([shell, '-NoProfile', '-Command', command], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def build_reader() -> Path:
    """Build the reader for the installed Argus version, once per version."""
    version = argus_version()
    home = CACHE / f'reader-{version}'
    exe = home / 'argus-reader.exe'
    source = (READER / 'src/main.rs').read_text(encoding='utf-8')
    built = home / 'src/main.rs'
    if exe.is_file() and built.is_file() and built.read_text(encoding='utf-8') == source:
        return exe
    sys.stderr.write(f'Building the history reader for Argus {version}. The first build takes a few minutes.\n')
    built.parent.mkdir(parents=True, exist_ok=True)
    built.write_text(source, encoding='utf-8')
    manifest = (READER / 'Cargo.toml').read_text(encoding='utf-8')
    (home / 'Cargo.toml').write_text(manifest.replace('tag = "v0.9.2"', f'tag = "v{version}"'), encoding='utf-8')
    cargo = shutil.which('cargo')
    if cargo is None:
        raise FileNotFoundError('cargo is not on PATH; the history reader needs Rust to build')
    # Build elsewhere and keep only the program: cargo's build folder is over 500 MB.
    with tempfile.TemporaryDirectory(prefix='argus-build-') as target:
        subprocess.run([cargo, 'build', '--release', '--quiet', '--target-dir', target], cwd=home, check=True)
        shutil.copy2(Path(target) / 'release/argus-reader.exe', exe)
    return exe


def copy_days(history: Path, target: Path, wanted: Range) -> None:
    """Copy the UTC day files the range touches, leaving Argus's own untouched."""
    first = datetime.fromtimestamp(wanted.start / 1000, UTC).date() - timedelta(days=1)
    last = datetime.fromtimestamp(wanted.end / 1000, UTC).date() + timedelta(days=1)
    for path in history.iterdir():
        day = path.name[:10]
        if path.is_file() and (path.name == '.argus-history' or first.isoformat() <= day <= last.isoformat()):
            shutil.copy2(path, target / path.name)


def read_frames(history: Path, wanted: Range) -> Iterator[Frame]:
    exe = build_reader()
    with tempfile.TemporaryDirectory(prefix='argus-history-') as copy:
        copy_days(history, Path(copy), wanted)
        command = [str(exe), copy, str(wanted.start), str(wanted.end)]
        with subprocess.Popen(command, stdout=subprocess.PIPE, encoding='utf-8') as reader:
            yield from map(parse_frame, reader.stdout or ())
        if reader.returncode:
            raise subprocess.CalledProcessError(reader.returncode, command)


def average_counts(frames: Sequence[Frame]) -> Counter[str]:
    total: Counter[str] = Counter()
    for frame in frames:
        total.update(frame.counts)
    return Counter({name: count / len(frames) for name, count in total.items()}) if frames else total


def running(calm: Counter[str], counts: Counter[str]) -> str:
    grown = sorted(counts, key=lambda name: calm[name] - counts[name])[:8]
    if not calm:
        return 'processes running: ' + ', '.join(f'{name} {counts[name]:.0f}' for name in grown)
    changes = ', '.join(f'{name} {calm[name]:.0f} -> {counts[name]:.0f}' for name in grown)
    return f'processes running, outside every stretch -> here: {changes}'


def describe(span: Sequence[Block], program: str | None, calm: Counter[str]) -> list[str]:
    """Describe every reading from the first block of a stretch to its last."""
    frames = [frame for block in span for frame in block.frames]
    peak = max(frames, key=lambda f: f.use(program))
    worst = max(span, key=lambda block: mean([f.use(program) for f in block.frames]))
    use: Counter[str] = Counter()
    for frame in frames:
        use.update(frame.programs)
    machine = mean([f.cpu for f in frames])
    full = mean([100.0 * (f.cpu >= FULL) for f in frames])
    busiest = ', '.join(f'{name} {total / len(frames):.1f}%' for name, total in use.most_common(6))
    return [
        f'{local(span[0].start)} to {local(span[-1].start + BLOCK_MS)}',
        f'  average {mean([f.use(program) for f in frames]):.1f}%, peak {peak.use(program):.1f}% at {local(peak.ts)}',
        f'  worst 5 minutes: {mean([f.use(program) for f in worst.frames]):.1f}% from {local(worst.start)}',
        f'  whole machine: average {machine:.1f}%, at {FULL}% or more for {full:.0f}% of the readings',
        f'  busiest programs, average CPU: {busiest}',
        f'  CPU in no saved process: {max(0.0, machine - use.total() / len(frames)):.1f}%',
        f'  {running(calm, average_counts(frames))}',
    ]


def report(frames: Sequence[Frame], program: str | None, above: float) -> str:
    found = blocks(frames)
    heavy = stretches(found, program, above)
    spans = [[b for b in found if s[0].start <= b.start <= s[-1].start] for s in heavy]
    inside = {block.start for span in spans for block in span}
    calm = average_counts([f for block in found if block.start not in inside for f in block.frames])
    subject = program or 'whole machine'
    peak = max(frames, key=lambda f: f.use(program))
    average = mean([f.use(program) for f in frames])
    lines = [
        f'{len(frames)} readings, {local(frames[0].ts)} to {local(frames[-1].ts)} local time',
        f'{subject}: average {average:.1f}%, peak {peak.use(program):.1f}% at {local(peak.ts)}',
        'CPU is percent of the whole machine.',
        f'Stretches of 5-minute averages over {above:g}%, joined across gaps up to 10 minutes: {len(spans)}',
    ]
    return '\n'.join(lines + [line for span in spans for line in describe(span, program, calm)])


def main() -> int:
    parser = argparse.ArgumentParser(description='Heavy CPU stretches in Argus history (local times).')
    parser.add_argument('start')
    parser.add_argument('end')
    parser.add_argument('--program', help='one executable, such as MsMpEng.exe; the whole machine when left out')
    parser.add_argument('--above', type=float, help='CPU percent that counts as heavy; 12 for a program, else 60')
    parser.add_argument('--history', type=Path, default=HISTORY, help='the Argus history folder')
    args = parser.parse_args()
    wanted = parse_range(parser, args.start, args.end)
    frames = list(read_frames(args.history, wanted))
    if not frames:
        sys.stderr.write('Argus recorded nothing in this range.\n')
        return 1
    above = args.above if args.above is not None else (12.0 if args.program else 60.0)
    sys.stdout.write(report(frames, args.program, above) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
