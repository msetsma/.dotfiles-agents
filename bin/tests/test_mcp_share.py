"""One stdio program shared over HTTP: the token, one copy for all, idle close and recovery."""

from __future__ import annotations

import http.client
import json
import socket
import struct
import sys
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import mcp_share
import pytest


# Answers with its own pid, so a test can tell copies apart.
PROGRAM = """
import json, os, sys, time
for line in sys.stdin:
    m = json.loads(line)
    if 'id' not in m:
        continue
    if m['method'] == 'die':
        os._exit(3)
    if m['method'] == 'hang':
        time.sleep(60)
    result = {'pid': os.getpid(), 'echo': m.get('params')}
    if m['method'] == 'initialize':
        result = {'protocolVersion': '2025-11-25', 'serverInfo': {'name': 'fake'}}
    print(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': result}), flush=True)
"""


@pytest.fixture
def server() -> Iterator[mcp_share.SharedServer]:
    shared = mcp_share.Shared([sys.executable, '-c', PROGRAM], idle=0.0, reply=3.0)
    with mcp_share.SharedServer(0, 't', shared) as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        yield srv
        srv.shutdown()
        shared.close()


def _http(srv, message, *, bearer='t', verb='POST') -> tuple[int, dict | None]:
    conn = http.client.HTTPConnection('127.0.0.1', srv.server_port, timeout=30)
    try:
        body = message if isinstance(message, str) else json.dumps(message)
        conn.request(verb, '/mcp', body, {'authorization': f'Bearer {bearer}'})
        response = conn.getresponse()
        text = response.read()
        return response.status, json.loads(text) if text else None
    finally:
        conn.close()


def _call(srv, number, method='tools/call', params=None) -> dict:
    status, reply = _http(srv, {'jsonrpc': '2.0', 'id': number, 'method': method, 'params': params or {}})
    assert status == 200
    assert reply is not None
    return reply


def test_wrong_token_never_reaches_the_program(server) -> None:
    message = {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}
    assert _http(server, message, bearer='x') == (401, None)
    assert _http(server, message, bearer='') == (401, None)
    assert _http(server, '', bearer='x', verb='GET') == (401, None)
    assert server.shared._copy is None


def test_sessions_at_once_share_one_copy_and_get_their_own_answers(server) -> None:
    with ThreadPoolExecutor(8) as pool:
        replies = list(pool.map(lambda n: _call(server, n, params={'n': n, 'text': 'naïve'}), range(40)))
    assert [r['id'] for r in replies] == list(range(40))
    assert [r['result']['echo']['n'] for r in replies] == list(range(40))
    assert len({r['result']['pid'] for r in replies}) == 1


@pytest.mark.parametrize(('asked', 'given'), [('2025-06-18', '2025-06-18'), ('2099-01-01', '2025-11-25')])
def test_each_session_gets_the_version_it_asked_for(server, asked, given) -> None:
    reply = _call(server, 'a', 'initialize', {'protocolVersion': asked})
    assert reply['id'] == 'a'
    assert reply['result'] == {'protocolVersion': given, 'serverInfo': {'name': 'fake'}}


def test_notifications_streams_and_bad_bodies(server) -> None:
    assert _http(server, {'jsonrpc': '2.0', 'method': 'notifications/initialized'}) == (202, None)
    assert _http(server, '', verb='GET') == (405, None)
    assert _http(server, 'not json') == (400, None)
    assert _http(server, '[]') == (400, None)


def test_idle_copy_is_closed_and_the_next_call_starts_another(server) -> None:
    first = _call(server, 1)['result']['pid']
    server.shared.close_if_idle()
    assert server.shared._copy is None
    assert _call(server, 2)['result']['pid'] != first


@pytest.mark.parametrize('trouble', ['die', 'hang'])
def test_a_dead_or_stuck_copy_is_an_error_and_then_replaced(server, trouble) -> None:
    first = _call(server, 1)['result']['pid']
    assert 'did not answer' in _call(server, 2, trouble)['error']['message']
    after = _call(server, 3)
    assert after['id'] == 3
    assert after['result']['pid'] != first


def test_missing_program_is_an_error_not_a_crash() -> None:
    reply = mcp_share.Shared(['no-such-program-here']).answer({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
    assert reply is not None
    assert 'did not answer' in reply['error']['message']


def test_client_that_resets_its_connection_leaves_no_traceback(server, capfd) -> None:
    with socket.create_connection(('127.0.0.1', server.server_port)) as conn:
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('hh', 1, 0))
        conn.sendall(b'POST')
    assert _call(server, 1)['id'] == 1
    assert 'Traceback' not in capfd.readouterr().err
