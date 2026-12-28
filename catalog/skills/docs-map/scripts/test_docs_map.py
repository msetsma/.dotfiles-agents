"""Tests: ``uv run --no-project --with pytest pytest`` in this folder."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from docs_map import ConfigError, check, fold, layout, lonely, main, page, read_repo, starter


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
    assert lonely(read_repo(root, [])) == ['ALONE.md']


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
    assert main(['links', str(root), 'PLACES.md']) == 0
    assert main(['links', str(root), 'NO.md']) == 1
    assert main(['build', str(root), str(config), str(out / 'map.html')]) == 0
    assert '__DATA__' not in (out / 'map.html').read_text('utf-8')
