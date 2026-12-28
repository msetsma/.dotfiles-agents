"""Tests: ``uv run --no-project --with pytest pytest`` in this folder."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from docs_map import ConfigError, check, fold, layout, main, page, read_repo, starter


FILES = {
    'AGENTS.md': 'Use the skill `.claude/skills/find-birds/`. Rules are in `docs/RULES.md`.',
    'CLAUDE.md': '@AGENTS.md\n',
    'docs/RULES.md': 'See [places](PLACES.md#north) and\n[gone](GONE.md).\n\n```\n[example](NOT_THERE.md)\n```\n',
    'docs/PLACES.md': 'Nothing. <!-- RULES.md --> Write `[text](file.md)` for a link.',
    'docs/ALONE.md': 'We run the tests.',
    '.claude/skills/find-birds/SKILL.md': 'Read [shared](shared.md), then `brief.md`.',
    '.claude/skills/find-birds/shared.md': 'See `RULES.md`.',
    '.claude/skills/find-birds/brief.md': 'See `docs/PLACES.md`.',
    '.claude/skills/count-birds/SKILL.md': 'Read `.claude/skills/find-birds/shared.md`.',
    '.claude/skills/run/SKILL.md': 'After find-birds, read `find-birds/shared.md`.',
    'node_modules/x/README.md': 'See AGENTS.md',
    '.copies/other/README.md': 'See AGENTS.md',
}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for name, text in FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, 'utf-8')
    return tmp_path


def test_every_link_is_one_that_a_file_has(root):
    assert read_repo(root, []).out() == {
        'AGENTS.md': ['find-birds', 'RULES.md'],
        'RULES.md': ['PLACES.md'],
        'PLACES.md': [],
        'ALONE.md': [],
        'find-birds': ['shared.md', 'PLACES.md'],
        'shared.md': ['RULES.md'],
        'count-birds': ['shared.md'],
        'run': ['find-birds', 'shared.md'],
    }


def test_a_link_says_where_it_is(root):
    repo = read_repo(root, [])
    assert repo.links['docs/RULES.md', 'docs/PLACES.md'] == ['docs/RULES.md:1']


def test_only_a_real_markdown_link_is_broken(root):
    assert read_repo(root, []).broken == ['docs/RULES.md:2 -> GONE.md']


def test_docs_that_nothing_points_to(root):
    assert read_repo(root, []).lonely == ['docs/ALONE.md']
    assert read_repo(root, [], most=2).lonely == ['docs/ALONE.md'], 'Folding must not hide it'


def test_a_skill_with_an_ordinary_word_as_name_needs_code(root):
    (root / 'docs/ALONE.md').write_text('Use `run` here.', 'utf-8')
    assert read_repo(root, []).out()['ALONE.md'] == ['run']


def test_two_files_with_one_name(root):
    (root / 'web').mkdir()
    (root / 'web/RULES.md').write_text('x', 'utf-8')
    out = read_repo(root, []).out()
    assert {'docs/RULES.md', 'web/RULES.md'} <= out.keys()
    assert out['shared.md'] == [], 'It does not say which of the two it means'


def test_exclude_leaves_files_out(root):
    assert 'ALONE.md' not in read_repo(root, ['docs/A*']).out()


def test_many_files_become_folders(root):
    for number in range(40):
        (root / f'docs/deep/{number}').mkdir(parents=True)
        (root / f'docs/deep/{number}/a{number}.md').write_text('See RULES.md', 'utf-8')
    repo = read_repo(root, [], most=12)
    assert len(repo.nodes) <= 12
    assert sum(len(node.files) for node in repo.nodes.values()) == 49
    assert 'AGENTS.md' in repo.named()


def test_folding_ends_when_all_files_are_at_the_top(tmp_path):
    for number in range(5):
        (tmp_path / f'{number}.md').write_text('x', 'utf-8')
    assert len(fold(read_repo(tmp_path, []).nodes, 2)) == 5


def test_the_starter_config_is_right(root):
    repo = read_repo(root, [])
    config = starter(repo, 'Birds')
    check(config, repo)
    assert [column['title'] for column in config['columns']] == ['Start', 'Skills', 'Shared', 'Docs']


def test_a_line_that_is_not_a_real_link_is_refused(root):
    repo = read_repo(root, [])
    config = starter(repo, 'Birds')
    config['main'].append(['PLACES.md', 'AGENTS.md'])
    config['hide'].append('NEW.md')
    config['columns'][0]['files'] = []
    with pytest.raises(ConfigError) as error:
        check(config, repo)
    assert 'does not point to' in str(error.value)
    assert '"NEW.md" is not a box' in str(error.value)
    assert '"AGENTS.md" has no place' in str(error.value)


def test_no_boxes_overlap(root):
    repo = read_repo(root, [])
    config = starter(repo, 'Birds')
    docs = config['columns'][-1]['files']
    config['below']['files'] = [docs.pop(), docs.pop()]
    boxes, _, width, height = layout(config)
    places = list(boxes.values())
    for i, (x, y, w, h) in enumerate(places):
        assert x >= 0
        assert x + w <= width
        assert y + h <= height
        for u, v, q, r in places[i + 1 :]:
            assert x + w <= u or u + q <= x or y + h <= v or v + r <= y


def test_a_name_cannot_end_the_script(root):
    repo = read_repo(root, [])
    config = starter(repo, '<b>Birds</b>')
    config['labels'] = {'AGENTS.md': '</script><script>alert(1)</script>'}
    text = page(config, repo)
    assert 'alert(1)</script>' not in text
    assert '<b>Birds' not in text


def test_the_commands(root, tmp_path_factory, capsys):
    out = tmp_path_factory.mktemp('out')
    config = out / 'map.json'
    assert main(['scan', str(root), '--config', str(config)]) == 0
    assert json.loads(capsys.readouterr().out)['broken_links'] == ['docs/RULES.md:2 -> GONE.md']
    assert main(['scan', str(root), '--config', str(config)]) == 1, 'It must not replace a config'
    assert main(['build', str(root), str(config), str(out / 'map.html')]) == 0
    assert '__DATA__' not in (out / 'map.html').read_text('utf-8')


def write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, 'utf-8')
    return root


def links(capsys, root: Path, name: str) -> dict:
    assert main(['links', str(root), name]) == 0
    return json.loads(capsys.readouterr().out)


def test_links_of_one_file_have_a_direction_and_a_line(root, capsys):
    answer = links(capsys, root, 'docs/RULES.md')
    assert answer == {
        'files': ['docs/RULES.md'],
        'points_to': {'docs/PLACES.md': ['docs/RULES.md:1']},
        'named_in': {
            '.claude/skills/find-birds/shared.md': ['.claude/skills/find-birds/shared.md:1'],
            'AGENTS.md': ['AGENTS.md:1'],
        },
    }
    for name in ('RULES.md', './docs/RULES.md', str(root / 'docs/RULES.md')):
        assert links(capsys, root, name) == answer


def test_links_of_a_skill_a_file_in_it_a_folder_and_a_pointer(root, capsys):
    skill = links(capsys, root, 'find-birds')
    assert len(skill['files']) == 3
    assert skill['points_to'].keys() == {'docs/RULES.md', 'docs/PLACES.md'}
    assert links(capsys, root, 'brief.md')['named_in'].keys() == {'.claude/skills/find-birds/SKILL.md'}
    assert links(capsys, root, 'docs/')['points_to'] == {}
    assert links(capsys, root, 'CLAUDE.md')['files'] == ['AGENTS.md']


def test_links_says_when_a_name_is_unknown_or_not_clear(root, capsys):
    write(root, {'web/RULES.md': 'x'})
    assert main(['links', str(root), 'NO.md']) == 1
    assert main(['links', str(root), 'RULES.md']) == 1
    assert 'docs/RULES.md, web/RULES.md' in capsys.readouterr().err


@pytest.mark.parametrize(
    ('text', 'name'),
    [
        ('[a](docs/My%20File.md)', 'docs/My File.md'),
        ('[a](<docs/My File.md>)', 'docs/My File.md'),
        ('Read `docs/My File.md`.', 'docs/My File.md'),
        ('[a](/docs/guide.md)', 'docs/guide.md'),
        ('[a](docs/guide.md "Title")', 'docs/guide.md'),
        ('[a]: docs/guide.md#top', 'docs/guide.md'),
        ('<a href="docs/guide.md">a</a>', 'docs/guide.md'),
        ('[a](docs/)', 'docs/README.md'),
        ('docs/a+b.md', 'docs/a+b.md'),
        ('(docs/a+b.md)', 'docs/a+b.md'),
        ('[a](docs/a+b.md)', 'docs/a+b.md'),
        ('`docs/[slug].mdx`', 'docs/[slug].mdx'),
        ('[a](docs/[slug].mdx)', 'docs/[slug].mdx'),
        ('docs/R&D.md', 'docs/R&D.md'),
        ('[a](docs/x_(y).md)', 'docs/x_(y).md'),
        ('see docs/x_(y).md.', 'docs/x_(y).md'),
        ('[a](docs/%C3%9Cbersicht.md)', 'docs/Übersicht.md'),
        ('--config=docs/guide.md', 'docs/guide.md'),
    ],
)
def test_ways_to_write_a_link(tmp_path, text, name):
    write(tmp_path, {'README.md': f'One\n{text}', name: 'x', 'other/File.md': 'x'})
    repo = read_repo(tmp_path, [])
    assert repo.links == {('README.md', name): ['README.md:2']}
    assert repo.broken == []
    assert repo.lonely == ['other/File.md']


@pytest.mark.parametrize(
    'text',
    [
        'https://x.com/@a/docs/RULES.md and https://x.com/f?p=docs/RULES.md',
        '[a](https://x.com/RULES.md) [b](mailto:a@RULES.md)',
        '<!-- docs/RULES.md -->',
        'docs/RULES.md.bak',
        '[^1]: a note',
    ],
)
def test_what_is_not_a_link(tmp_path, text):
    repo = read_repo(write(tmp_path, {'README.md': text, 'docs/RULES.md': 'x'}), [])
    assert repo.links == {}
    assert repo.broken == []


def test_a_broken_link_is_not_drawn_to_another_file(tmp_path):
    write(tmp_path, {'docs/a.md': '[RULES.md](RULES.md)', 'web/deep/RULES.md': 'x', 'RULES2.md': 'x'})
    repo = read_repo(tmp_path, [])
    assert repo.broken == ['docs/a.md:1 -> RULES.md']
    assert repo.links == {}


@pytest.mark.parametrize(
    'text',
    [
        '- a\n  - b\n\n      ```\n      [z](gone.md)\n      ```\n',
        '> ```\n> [z](gone.md)\n> ```\n',
        'Write ``[z](gone.md)`` here',
        '```\n[z](gone.md)',
        '<!-- [z](gone.md) -->',
    ],
)
def test_an_example_in_code_is_not_broken(tmp_path, text):
    assert read_repo(write(tmp_path, {'README.md': text}), []).broken == []


def test_a_comment_mark_in_code_hides_nothing(tmp_path):
    write(tmp_path, {'README.md': 'Open `<!--`\n\n[a](a.md) [b](gone.md)\n\nand close `-->`', 'a.md': 'x'})
    repo = read_repo(tmp_path, [])
    assert repo.links == {('README.md', 'a.md'): ['README.md:3']}
    assert repo.broken == ['README.md:3 -> gone.md']


def test_the_path_of_a_script_names_the_skill(root):
    write(root, {'docs/ALONE.md': 'One\nRun `.claude/skills/find-birds/scripts/go.py` and `skills/run/go.py`'})
    repo = read_repo(root, [])
    assert repo.out()['ALONE.md'] == ['find-birds', 'run']
    assert repo.links['docs/ALONE.md', '.claude/skills/run'] == ['docs/ALONE.md:2']


def test_a_path_says_which_of_two_skills_it_means(root):
    write(root, {'.agents/skills/find-birds/SKILL.md': 'x', 'docs/ALONE.md': 'Use find-birds.'})
    repo = read_repo(root, [])
    assert ('AGENTS.md', '.claude/skills/find-birds') in repo.links
    assert ('AGENTS.md', '.agents/skills/find-birds') not in repo.links
    assert repo.out()['ALONE.md'] == []


def test_files_that_a_tool_opens_are_not_lonely(tmp_path):
    opened = ['web/CLAUDE.md', 'web/AGENTS.md', '.claude/agents/a.md', '.github/ISSUE_TEMPLATE/bug.md', 'SKILL.md']
    write(tmp_path, dict.fromkeys([*opened, '.claude/skills/a/SKILL.md', '.claude/skills/a/old.md'], 'x'))
    assert read_repo(tmp_path, []).lonely == ['.claude/skills/a/old.md']


def test_a_byte_order_mark_does_not_matter(root):
    (root / 'CLAUDE.md').write_text('@AGENTS.md', 'utf-8-sig')
    assert 'CLAUDE.md' not in read_repo(root, []).named()


def test_git_says_which_files_count(tmp_path):
    write(tmp_path, {'.gitignore': 'secret.md', 'secret.md': 'x', 'README.md': 'x', 'docs/build/windows.md': 'x'})
    subprocess.run([shutil.which('git') or 'git', 'init', '-q', str(tmp_path)], check=True)
    assert read_repo(tmp_path, []).named().keys() == {'README.md', 'windows.md'}


def test_it_works_without_git(root, monkeypatch):
    monkeypatch.setattr(shutil, 'which', lambda _: None)
    write(root, {'build/made.md': 'x'})
    assert len(read_repo(root, []).nodes) == 8


def test_a_wrong_config_gets_a_message(root):
    repo = read_repo(root, [])
    config = starter(repo, 'Birds')
    config['side'] = [['PLACES.md', 'AGENTS.md'], ['AGENTS.md', 'RULES.md', 'PLACES.md']]
    config['below']['files'] = [name for column in config['columns'] for name in column['files']]
    for column in config['columns']:
        column['files'] = []
    with pytest.raises(ConfigError) as error:
        check(config, repo)
    assert '"PLACES.md" does not point to "AGENTS.md"' in str(error.value)
    assert 'A line needs two names' in str(error.value)
    assert 'at least one column with a box' in str(error.value)


def test_the_page_has_the_real_links(root):
    repo = read_repo(root, [])
    text = page(starter(repo, '__DATA__'), repo)
    found = re.search(r'<script[^>]*id="data"[^>]*>(.*?)</script>', text, re.DOTALL)
    assert found
    data = json.loads(found.group(1))
    assert data['out'] == repo.out()
    assert ['AGENTS.md', 'find-birds'] in data['main']
    assert '<title>__DATA__</title>' in text
