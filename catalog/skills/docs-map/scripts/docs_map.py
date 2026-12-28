"""Map how the Markdown docs, agent instructions and skills of a repo point to each other.

python docs_map.py scan REPO [--config map.json]     list files, links and problems, and write a starter config
python docs_map.py links REPO NAME                   every link to and from one file, with its line
python docs_map.py build REPO map.json OUTPUT.html   check the config against the real links, and make the page

Only the standard library. It reads the repo and writes only the config and the page. --exclude GLOB leaves files out.
"""

from __future__ import annotations

import argparse
import fnmatch
import html
import io
import json
import posixpath
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path


TEMPLATE = Path(__file__).parents[1] / 'references' / 'template.html'
ENTRY = {'agents.md', 'claude.md', 'gemini.md', 'readme.md'}
SUFFIXES = ('.md', '.mdx')
SKIPPED = {'node_modules', 'vendor', 'dist', 'build'}
HIDDEN = {'.agents', '.claude', '.codex', '.cursor', '.gemini', '.github', '.opencode'}
MOST_NODES = 30
MOST_IN_COLUMN = 10
WIDTH, BOX_HEIGHT, PITCH, MARGIN = 728, 40, 54, 8
MIN_GAP = 56

FENCE = re.compile(r'^( {0,3})(```+|~~~+).*?^ {0,3}\2', re.MULTILINE | re.DOTALL)
CODE = re.compile(r'(?<!`)`[^`\n]+`(?!`)')
COMMENT = re.compile(r'<!--.*?-->', re.DOTALL)
MD_LINK = re.compile(r'\]\(\s*<?([^)\s>]+)|^\s*\[[^\]]+\]:\s*(\S+)', re.MULTILINE)
PATH = re.compile(r'(?<![\w/:.-])@?((?:[\w.~-]+/|\.{1,2}/)*[\w.-]+\.mdx?)\b(?![\w/])')
POINTER = re.compile(r'\s*@([\w./-]+\.mdx?)\s*')


@dataclass(frozen=True)
class Node:
    """One box: a file, a skill with the files in its folder, or a whole folder."""

    key: str
    kind: str
    files: list[str]
    home: str
    name: str = ''


@dataclass(frozen=True)
class Repo:
    nodes: dict[str, Node]
    links: dict[tuple[str, str], list[str]]
    broken: list[str] = field(default_factory=list)

    def named(self) -> dict[str, Node]:
        return {node.name: node for node in self.nodes.values()}

    def out(self) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {node.name: [] for node in self.nodes.values()}
        for source, target in sorted(self.links):
            found[self.nodes[source].name].append(self.nodes[target].name)
        return found


class ConfigError(Exception):
    """The config does not fit the repo."""


# Files ----------------------------------------------------------------------------------------------------------------


def markdown_files(root: Path, exclude: list[str]) -> dict[str, str]:
    """Every Markdown file that Git does not ignore, with its text. Without Git, every one."""
    command = ['git', '-C', str(root), 'ls-files', '-z', '--cached', '--others', '--exclude-standard']
    listed = subprocess.run(command, capture_output=True, check=False)
    if listed.returncode == 0:
        paths = [name for name in listed.stdout.decode('utf-8').split('\0') if name]
    else:
        paths = [path.relative_to(root).as_posix() for path in root.rglob('*') if path.is_file()]
    texts = {}
    for path in sorted(set(paths)):
        skipped = any(unread(part) for part in path.split('/')[:-1])
        skipped = skipped or any(fnmatch.fnmatch(path, glob) for glob in exclude)
        if path.lower().endswith(SUFFIXES) and not skipped and (root / path).is_file():
            texts[path] = (root / path).read_text('utf-8', 'replace')
    return texts


def unread(folder: str) -> bool:
    """Folders with copies of other projects. Of the hidden ones, only those with instructions for agents count."""
    return folder in SKIPPED or (folder.startswith('.') and folder not in HIDDEN)


def by_last_part(files: dict[str, str]) -> dict[str, list[str]]:
    found = defaultdict(list)
    for path in files:
        found[posixpath.basename(path)].append(path)
    return found


def blank(match: re.Match[str]) -> str:
    """Take text out, but keep the line numbers."""
    return '\n' * match.group().count('\n')


def resolve(target: str, source: str, files: dict[str, str], last: dict[str, list[str]]) -> str | None:
    """The file that a path means: from the file itself, from the root, or the only one that ends with it."""
    target = target.split('#')[0].split('?')[0]
    for base in (posixpath.dirname(source), ''):
        path = posixpath.normpath(posixpath.join(base, target))
        if path in files:
            return path
    same_end = '/' + target.removeprefix('./')
    ends = [path for path in last.get(posixpath.basename(target), []) if path.endswith(same_end)]
    return ends[0] if len(ends) == 1 else None


# Links ----------------------------------------------------------------------------------------------------------------


def file_links(root: Path, files: dict[str, str]) -> tuple[list[tuple[str, str, int]], list[str]]:
    """Links between files as (source, target, line), and the Markdown links that go nowhere."""
    links, broken, last = [], [], by_last_part(files)
    for source, raw in files.items():
        text = COMMENT.sub(blank, raw)
        for match in PATH.finditer(text):
            target = resolve(match.group(1), source, files, last)
            if target and target != source:
                links.append((source, target, text.count('\n', 0, match.start()) + 1))
        prose = CODE.sub('``', FENCE.sub(blank, text))
        for match in MD_LINK.finditer(prose):
            target = (match.group(1) or match.group(2)).split('#')[0].split('?')[0]
            line = prose.count('\n', 0, match.start(1) if match.group(1) else match.start(2)) + 1
            if not target.lower().endswith(SUFFIXES) or re.match(r'[a-z][a-z+.-]*:|//|/', target, re.IGNORECASE):
                continue
            path = posixpath.normpath(posixpath.join(posixpath.dirname(source), target))
            if not (root / path).exists():
                broken.append(f'{source}:{line} -> {target}')
    return links, broken


def skill_pattern(name: str) -> re.Pattern[str]:
    """How a text names a skill. A name of one word, such as "run", counts only as code, a command or a folder."""
    word = re.escape(name)
    end = r'(?![\w-]|/\w|\.\w)'
    if '-' in name:
        return re.compile(rf'(?<![\w-]){word}{end}')
    return re.compile(rf'(?<=`){word}(?=`)|(?<=`/){word}{end}|(?<=skills/){word}{end}')


def skill_links(files: dict[str, str], skills: dict[str, str]) -> list[tuple[str, str, int]]:
    """Texts that name a skill, as links to its SKILL.md. Of two skills with one name, only a neighbor counts."""
    links = []
    by_name = defaultdict(list)
    for folder in skills:
        by_name[posixpath.basename(folder)].append(folder)
    for name, folders in by_name.items():
        pattern = skill_pattern(name)
        for source, raw in files.items():
            near = [folder for folder in folders if source.startswith(posixpath.dirname(folder) + '/')]
            chosen = folders if len(folders) == 1 else near
            if len(chosen) != 1 or source.startswith(chosen[0] + '/'):
                continue
            text = COMMENT.sub(blank, raw)
            links += [
                (source, skills[chosen[0]], text.count('\n', 0, match.start()) + 1) for match in pattern.finditer(text)
            ]
    return links


# Boxes ----------------------------------------------------------------------------------------------------------------


def skill_folders(files: dict[str, str]) -> dict[str, str]:
    return {posixpath.dirname(path): path for path in files if path.endswith('/SKILL.md')}


def folder_of(path: str, skills: dict[str, str]) -> str | None:
    found = [folder for folder in skills if path.startswith(folder + '/')]
    return max(found, key=len) if found else None


def pointers(files: dict[str, str]) -> dict[str, str]:
    """Files with only "@OTHER.md" in them, such as a CLAUDE.md for AGENTS.md, and the file that they stand for."""
    last = by_last_part(files)
    found = {path: POINTER.fullmatch(text) for path, text in files.items()}
    targets = {path: resolve(match.group(1), path, files, last) for path, match in found.items() if match}
    return {path: target for path, target in targets.items() if target and target != path and target not in targets}


def make_nodes(files: dict[str, str], links: list[tuple[str, str, int]]) -> dict[str, Node]:
    """One box for each file. The files of a skill share one, except a file that two other skills use."""
    skills = skill_folders(files)
    used_by = defaultdict(set)
    for source, target, _ in links:
        used_by[target].add(folder_of(source, skills))
    nodes: dict[str, Node] = {}
    standing_in = pointers(files)
    for path in [path for path in files if path not in standing_in]:
        folder = folder_of(path, skills)
        shared = folder and path != skills[folder] and len(used_by[path] - {folder, None}) > 1
        if folder and not shared:
            node = nodes.setdefault(folder, Node(folder, 'skill', [], posixpath.dirname(folder)))
            node.files.append(path)
        else:
            entry = '/' not in path and path.lower() in ENTRY
            kind = 'shared' if shared else 'entry' if entry else 'doc'
            nodes[path] = Node(path, kind, [path], posixpath.dirname(path))
    return nodes


def fold(nodes: dict[str, Node], most: int) -> dict[str, Node]:
    """Put whole folders in one box, the deepest first, until there are few enough boxes."""
    nodes = dict(nodes)
    while len(nodes) > most:
        homes = defaultdict(list)
        for node in nodes.values():
            if node.home:
                homes[node.home].append(node)
        if not homes:
            break
        deepest = max(home.count('/') for home in homes)
        level = {home: inside for home, inside in homes.items() if home.count('/') == deepest}
        home, inside = max(level.items(), key=lambda item: (len(item[1]), item[0]))
        if len(inside) == 1:
            for node in (inside[0] for inside in level.values()):
                nodes[node.key] = replace(node, home=posixpath.dirname(node.home))
            continue
        for node in inside:
            del nodes[node.key]
        key = home + '/'
        nodes[key] = Node(key, 'folder', [path for node in inside for path in node.files], posixpath.dirname(home))
    return nodes


def with_names(nodes: dict[str, Node]) -> dict[str, Node]:
    """Name each box with the shortest end of its path that no other box has."""
    parts = {key: key.rstrip('/').split('/') for key in nodes}
    named = {}
    for key, node in nodes.items():
        ends = [parts[key][-size:] for size in range(1, len(parts[key]) + 1)]
        alone = [end for end in ends if sum(other[-len(end) :] == end for other in parts.values()) == 1]
        name = '/'.join(alone[0] if alone else ends[-1])
        named[key] = replace(node, name=name + ('/' if node.kind == 'folder' else ''))
    return named


def read_repo(root: Path, exclude: list[str], most: int = MOST_NODES) -> Repo:
    files = markdown_files(root, exclude)
    links, broken = file_links(root, files)
    links += skill_links(files, skill_folders(files))
    nodes = with_names(fold(make_nodes(files, links), most))
    owner = {path: key for key, node in nodes.items() for path in node.files}
    owner |= {path: owner[target] for path, target in pointers(files).items()}
    between = defaultdict(set)
    for source, target, line in links:
        a, b = owner[source], owner[target]
        if a != b:
            between[a, b].add((source, line))
    return Repo(nodes, {pair: [f'{f}:{n}' for f, n in sorted(where)] for pair, where in between.items()}, broken)


def lonely(repo: Repo) -> list[str]:
    """Docs that nothing points to. An agent finds a skill by its description, and a person opens the entry files."""
    targets = {target for _, target in repo.links}
    return sorted(n.name for n in repo.nodes.values() if n.kind in {'doc', 'shared'} and n.key not in targets)


# Config ---------------------------------------------------------------------------------------------------------------


def starter(repo: Repo, title: str) -> dict:
    """A first layout: where to start, the skills, what they share, and the docs that the others use most."""
    used = Counter(target for _, target in repo.links)
    kinds = defaultdict(list)
    for node in sorted(repo.nodes.values(), key=lambda node: (-used[node.key], node.name)):
        kinds[node.kind].append(node.name)
    docs = kinds['doc'] + kinds['folder']
    parts = [('Start', kinds['entry']), ('Skills', kinds['skill']), ('Shared', kinds['shared']), ('Docs', docs)]
    columns = [{'title': name, 'files': files[:MOST_IN_COLUMN]} for name, files in parts if files]
    rest = [name for _, files in parts for name in files[MOST_IN_COLUMN:]]
    out = repo.out()
    place = {name: i for i, column in enumerate(columns) for name in column['files']}
    main = [[a, b] for a in place for b in out[a] if place.get(b) == place[a] + 1]
    return {
        'title': title,
        'columns': columns,
        'below': {'title': 'More docs', 'files': rest},
        'labels': {},
        'main': main,
        'side': [],
        'hide': [],
    }


def check(config: dict, repo: Repo) -> None:
    """Say everything that is wrong at once."""
    known, out, wrong = repo.named(), repo.out(), []
    placed = [name for column in config['columns'] for name in column['files']] + config['below']['files']
    every = placed + config['hide']
    wrong += [f'"{name}" is not a box of this repo' for name in {*every, *config['labels']} if name not in known]
    wrong += [f'"{name}" is there {n} times' for name, n in Counter(every).items() if n > 1]
    wrong += [f'"{name}" has no place. Put it in a column, below, or in hide' for name in known if name not in every]
    lines = [tuple(pair) for pair in config['main'] + config['side']]
    for a, b in lines:
        if a in known and b not in out[a]:
            wrong.append(f'"{a}" does not point to "{b}", so do not draw that line')
        if a not in placed or b not in placed:
            wrong.append(f'The line from "{a}" to "{b}" needs both boxes on the map')
    if not config['columns']:
        wrong.append('There must be at least one column')
    if wrong:
        raise ConfigError('\n'.join(sorted(set(wrong))))


# Page -----------------------------------------------------------------------------------------------------------------


def box_width(names: list[str], labels: dict[str, str]) -> int:
    """About 7 pixels for a letter of a name and 6 for one of a label."""
    longest = max(max(len(name) * 7, len(labels.get(name, '')) * 6) for name in names)
    return min(180, max(96, longest + 18))


def layout(config: dict) -> tuple[dict[str, list[int]], list[list], int, int]:
    """The box [x, y, width, height] of each name, the headings [x, y, text], and the size of the drawing."""
    columns, labels = [c for c in config['columns'] if c['files']], config['labels']
    widths = [box_width(column['files'], labels) for column in columns]
    width = max(WIDTH, sum(widths) + MIN_GAP * (len(widths) - 1) + 2 * MARGIN)
    gap = (width - 2 * MARGIN - sum(widths)) / max(1, len(widths) - 1)
    rows = max(len(column['files']) for column in columns)
    boxes, headings, x = {}, [], float(MARGIN)
    for column, wide in zip(columns, widths, strict=True):
        top = 26 + (rows - len(column['files'])) * PITCH / 2
        headings.append([round(x), round(top - 10), column['title']])
        for i, name in enumerate(column['files']):
            boxes[name] = [round(x), round(top + i * PITCH), wide, BOX_HEIGHT]
        x += wide + gap
    height = 26 + rows * PITCH
    below = config['below']['files']
    if below:
        across = 4 if box_width(below, labels) <= (width - 2 * MARGIN) / 4 - 8 else 3
        wide = (width - 2 * MARGIN + 8) / across
        top = height + 40
        headings.append([MARGIN, top - 10, config['below']['title']])
        for i, name in enumerate(below):
            boxes[name] = [round(MARGIN + i % across * wide), top + i // across * 48, round(wide - 8), BOX_HEIGHT]
        height = top + ((len(below) - 1) // across + 1) * 48
    return boxes, headings, width, height


def page(config: dict, repo: Repo) -> str:
    boxes, headings, width, height = layout(config)
    data = {
        'boxes': boxes,
        'headings': headings,
        'labels': config['labels'],
        'out': {a: [b for b in targets if b in boxes] for a, targets in repo.out().items() if a in boxes},
        'main': config['main'],
        'side': config['side'],
        'below': config['below']['files'],
        'size': [width, height],
    }
    block = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')
    return TEMPLATE.read_text('utf-8').replace('__TITLE__', html.escape(config['title'])).replace('__DATA__', block)


# Commands -------------------------------------------------------------------------------------------------------------


def scan(args: argparse.Namespace) -> dict:
    repo = read_repo(args.repo, args.exclude, args.most)
    if not repo.nodes:
        raise ConfigError(f'No Markdown files in {args.repo}')
    if args.config:
        if args.config.exists() and not args.force:
            raise ConfigError(f'{args.config} is there already. Use --force to replace it')
        config = starter(repo, f'How the docs of {args.repo.name} link together')
        args.config.write_text(json.dumps(config, indent=2, ensure_ascii=False) + '\n', 'utf-8')
    return {
        'boxes': {
            n.name: {'kind': n.kind, 'files': len(n.files), 'points_to': repo.out()[n.name]}
            for n in repo.nodes.values()
        },
        'links': len(repo.links),
        'broken_links': repo.broken,
        'nothing_points_to': lonely(repo),
    }


def links_of(args: argparse.Namespace) -> dict:
    repo = read_repo(args.repo, args.exclude, args.most)
    node = repo.named().get(args.name)
    if not node:
        raise ConfigError(f'"{args.name}" is not a box. There are: {", ".join(sorted(repo.named()))}')
    return {
        'points_to': {repo.nodes[b].name: where for (a, b), where in repo.links.items() if a == node.key},
        'named_in': {repo.nodes[a].name: where for (a, b), where in repo.links.items() if b == node.key},
    }


def build(args: argparse.Namespace) -> dict:
    repo = read_repo(args.repo, args.exclude, args.most)
    config = json.loads(args.map.read_text('utf-8'))
    check(config, repo)
    args.output.write_text(page(config, repo), 'utf-8')
    return {'page': str(args.output.resolve())}


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = top.add_subparsers(required=True)
    for name, run in (('scan', scan), ('links', links_of), ('build', build)):
        command = commands.add_parser(name)
        command.set_defaults(run=run)
        command.add_argument('repo', type=lambda text: Path(text).resolve())
        command.add_argument('--exclude', action='append', default=[], metavar='GLOB')
        command.add_argument('--most', type=int, default=MOST_NODES, help='fold folders above this number of boxes')
        if name == 'scan':
            command.add_argument('--config', type=Path, help='write a starter config here')
            command.add_argument('--force', action='store_true', help='replace a config that is there')
        elif name == 'links':
            command.add_argument('name')
        else:
            command.add_argument('map', type=Path)
            command.add_argument('output', type=Path)
    return top


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding='utf-8')
    args = parser().parse_args(argv)
    try:
        answer = args.run(args)
    except (ConfigError, OSError, json.JSONDecodeError, KeyError) as error:
        sys.stderr.write(f'{type(error).__name__}: {error}\n')
        return 1
    sys.stdout.write(json.dumps(answer, indent=2, ensure_ascii=False) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
