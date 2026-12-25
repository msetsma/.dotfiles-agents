"""Tests: ``uv run --no-project --with pytest pytest`` in this folder."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import agent_activity
from agent_activity import claude_calls, programs
from argus_history import BLOCK_MS, Frame, blocks, parse_frame, report, stretches
from argus_mcp import answer
from redact import redact
from timerange import Range


BASE = 1_798_160_400_000
SECRET = 'Zx9' + 'q7Lm2' * 5


@pytest.mark.parametrize(
    'command',
    [
        f'export GITHUB_TOKEN={SECRET}; gh pr list',
        f'MY_API_KEY="{SECRET}" node run.mjs',
        f'curl -H "Authorization: Bearer {SECRET}" https://example.com',
        f'curl -u me:{SECRET} https://example.com',
        f'git clone https://me:{SECRET}@github.com/a/b',
        f'login --password {SECRET} --user me',
        f"tool --api-key '{SECRET}'",
        f'echo \'{{"client_secret": "{SECRET}"}}\'',
        f'echo ghp_{SECRET}',
        f'$env:DB_PASSWORD = "{SECRET}"',
        f'cat <<E\n-----BEGIN OPENSSH PRIVATE KEY-----\n{SECRET}\n',
    ],
)
def test_secrets_never_reach_the_output(command: str) -> None:
    assert SECRET not in redact(command)


@pytest.mark.parametrize(
    'command',
    [
        'git show 44461ebd2980238940e4406cdfa9691e69db6ed2',
        'uv run pytest -q tests/test_export.py',
        'grep -rn "def main" src | head -20',
    ],
)
def test_plain_commands_stay_readable(command: str) -> None:
    assert redact(command) == command


def test_programs_skips_heredocs_quotes_and_shell_words() -> None:
    command = (
        'cd x && A=1 /usr/bin/git.exe log | grep "a; rm b"\npython - <<\'E\'\nimport os\nE\nfor f in *; do cat $f; done'
    )
    assert programs(command) == {'git', 'grep', 'python', 'cat'}


def test_a_transcript_line_becomes_a_call() -> None:
    entry = {
        'timestamp': '2026-12-25T01:00:00.000Z',
        'sessionId': 's',
        'cwd': 'C:/work/repo/branch',
        'message': {'content': [{'type': 'tool_use', 'id': 't1', 'name': 'Bash', 'input': {'command': 'ls'}}]},
    }
    (call,) = claude_calls(entry, '')
    assert (call.id, call.ts, call.command) == ('t1', 1798160400000, 'ls')


def frame(minute: float, busy: float) -> Frame:
    return Frame(BASE + int(minute * 60_000), busy + 5, {'busy.exe': busy}, {'busy.exe': 1})


def test_stretches_join_near_blocks_and_split_far_ones() -> None:
    use = {0: 20.0, 5: 1.0, 10: 20.0, 60: 20.0}
    found = blocks([frame(minute, busy) for minute, busy in use.items()])
    starts = [[(block.start - BASE) // BLOCK_MS for block in s] for s in stretches(found, 'Busy.exe', 12)]
    assert starts == [[0, 2], [12]]


def test_report_names_the_peak() -> None:
    text = report([frame(0, 20), frame(1, 44.4), frame(30, 1)], 'busy.exe', 12)
    assert 'peak 44.4%' in text
    assert 'up to 10 minutes: 1' in text


def test_processes_of_one_program_add_up() -> None:
    line = {
        'ts': 1,
        'system': {'cpu': None},
        'processes': [{'name': 'A.exe', 'cpu': 1.5}, {'name': 'a.exe', 'cpu': 2}],
        'programs': [{'name': 'A.exe', 'count': 2}],
    }
    assert parse_frame(json.dumps(line)).use('A.EXE') == pytest.approx(3.5)


def test_an_argus_refusal_is_a_failure() -> None:
    result = {'content': [{'type': 'text', 'text': 'AI access is turned off in Argus.'}], 'isError': True}
    assert answer(json.dumps({'id': 2, 'result': result})) == (False, 'AI access is turned off in Argus.')
    assert not answer('')[0]


def test_repeated_and_undated_transcript_lines_count_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    part = {'type': 'tool_use', 'id': 't1', 'name': 'Bash', 'input': {'command': 'ls'}}
    dated = {'timestamp': '2026-12-25T01:00:00.000Z', 'message': {'content': [part]}}
    undated = {'message': {'content': [{**part, 'id': 't2'}]}}
    for name in ('a.jsonl', 'b.jsonl'):
        (tmp_path / name).write_text(f'{json.dumps(dated)}\n{json.dumps(undated)}\n', encoding='utf-8')
    monkeypatch.setattr(agent_activity, 'CLAUDE', tmp_path)
    monkeypatch.setattr(agent_activity, 'CODEX', tmp_path / 'none')
    assert [call.id for call in agent_activity.read_calls([Range(BASE - 1, BASE + 1)])] == ['t1']


def test_a_stretch_averages_its_calm_blocks_too_and_shows_unsaved_cpu() -> None:
    text = report([frame(0, 40), frame(5, 1), frame(10, 40)], 'busy.exe', 12)
    assert 'average 27.0%, peak 40.0%' in text.split('joined')[1]
    assert 'CPU in no saved process: 5.0%' in text
