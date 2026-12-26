"""The stdio bridge against a small stand-in for a shared server."""

from __future__ import annotations

import io
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import mcp_bridge
import pytest


HELLO = {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}}


class Server(ThreadingHTTPServer):
    """Hands out sessions s1, s2, ...; ``live`` is the one it still knows."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(('127.0.0.1', 0), Handler)
        self.live = ''
        self.opened = 0
        self.silent = False
        self.seen: list[tuple[str, str | None]] = []


class Handler(BaseHTTPRequestHandler):
    @property
    def _known(self) -> Server:
        assert isinstance(self.server, Server)
        return self.server

    def do_GET(self) -> None:
        self.send_error(404)

    def do_POST(self) -> None:
        message = json.loads(self.rfile.read(int(self.headers['content-length'])))
        self._known.seen.append((message['method'], self.headers['authorization']))
        if message['method'] == 'initialize':
            self._known.opened += 1
            self._known.live = f's{self._known.opened}'
            self._reply(message, {'protocolVersion': '2025-11-25'})
        elif self.headers['mcp-session-id'] != self._known.live:
            self.send_error(404)
        elif 'id' not in message:
            self.send_response(202)
            self.send_header('content-length', '0')
            self.end_headers()
        elif self._known.silent:
            self.send_response(200)
            self.send_header('content-type', 'text/event-stream')
            self.end_headers()
        else:
            self._reply(message, {'session': self._known.live, 'text': 'naïve'})

    def _reply(self, message: dict, result: dict) -> None:
        body = json.dumps({'jsonrpc': '2.0', 'id': message['id'], 'result': result}, ensure_ascii=False)
        self.send_response(200)
        self.send_header('content-type', 'text/event-stream')
        self.send_header('mcp-session-id', self._known.live)
        self.end_headers()
        self.wfile.write(f': ping\n\nevent: message\ndata: {body}\n\n'.encode())

    def log_request(self, code: int | str = '-', size: int | str = '-') -> None:
        return


@pytest.fixture
def server() -> Iterator[Server]:
    with Server() as srv:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        yield srv
        srv.shutdown()


def _bridge(port: int) -> tuple[mcp_bridge.Bridge, io.StringIO]:
    out = io.StringIO()
    return mcp_bridge.Bridge(f'http://127.0.0.1:{port}/mcp', {'Authorization': 'Bearer t'}, out), out


def _replies(out: io.StringIO) -> list[dict]:
    return [json.loads(line) for line in out.getvalue().splitlines()]


def _call(number: int) -> dict:
    return {'jsonrpc': '2.0', 'id': number, 'method': 'tools/call', 'params': {}}


def test_messages_pass_through_with_the_token(server: Server) -> None:
    bridge, out = _bridge(server.server_port)
    bridge.handle(HELLO)
    bridge.handle({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
    bridge.handle(_call(2))
    assert [r['id'] for r in _replies(out)] == [1, 2]
    assert _replies(out)[1]['result'] == {'session': 's1', 'text': 'naïve'}
    assert {token for _, token in server.seen} == {'Bearer t'}


def test_restarted_server_gets_a_new_session_unseen_by_the_client(server: Server) -> None:
    bridge, out = _bridge(server.server_port)
    bridge.handle(HELLO)
    server.live = 'forgotten'
    bridge.handle(_call(2))
    assert [(r['id'], r['result'].get('session')) for r in _replies(out)] == [(1, None), (2, 's2')]


def test_stream_that_ends_without_a_reply_is_an_error(server: Server) -> None:
    bridge, out = _bridge(server.server_port)
    bridge.handle(HELLO)
    server.silent = True
    bridge.handle(_call(2))
    assert 'without a reply' in _replies(out)[1]['error']['message']


def test_idle_client_gets_a_new_session_after_a_restart(server: Server) -> None:
    bridge, _out = _bridge(server.server_port)
    bridge.handle(HELLO)
    server.live = 'forgotten'
    bridge._stream(bridge._session)
    assert bridge._session['mcp-session-id'] == server.live == 's2'


def test_bad_lines_do_not_end_the_bridge(server: Server) -> None:
    bridge, out = _bridge(server.server_port)
    mcp_bridge._run(bridge, iter(['{nope\n', '[1]\n', json.dumps(HELLO) + '\n']))
    assert [r['id'] for r in _replies(out)] == [1]


def test_sessionless_protocol_is_declined_without_asking_the_server(server: Server) -> None:
    bridge, out = _bridge(server.server_port)
    bridge.handle({'jsonrpc': '2.0', 'id': 7, 'method': 'server/discover'})
    assert _replies(out)[0]['error']['code'] == mcp_bridge.METHOD_NOT_FOUND
    assert server.seen == []


def test_absent_server_is_an_error_not_a_new_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mcp_bridge, 'CONNECT_SECONDS', 0.0)
    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as closed:
        port = closed.server_port
    bridge, out = _bridge(port)
    bridge.handle(HELLO)
    assert 'not running' in _replies(out)[0]['error']['message']
