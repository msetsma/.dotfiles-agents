"""Share one stdio-only MCP server with every session, over HTTP.

For a program that cannot listen on a port itself (Argus). ``serve_host.py`` keeps
this running; it binds 127.0.0.1 and refuses any request without the bearer token
in ``MCP_BEARER_TOKEN``. Standard library only.

It starts the program for the first message and closes it after ten idle minutes,
so an app update does not leave an old copy running. All sessions talk to the same
copy, one message at a time: use it only for servers that keep no session state
and send no messages of their own.

Usage: python mcp_share.py --port 8105 -- <command> [args...]
"""

from __future__ import annotations

import argparse
import hmac
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import IO, Any


__all__ = ['Shared', 'SharedServer', 'main']

IDLE_SECONDS = 600.0
REPLY_SECONDS = 120.0
CLOSE_SECONDS = 5.0
LARGEST_BODY = 4_000_000
INTERNAL_ERROR = -32603
VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26')
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

log = logging.getLogger('mcp_share')

type Message = dict[str, Any]


class ProgramError(Exception):
    """The program closed or did not answer in time."""


class _Copy:
    """One running copy of the program, past its handshake."""

    def __init__(self, command: Sequence[str]) -> None:
        self._proc = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding='utf-8', creationflags=NO_WINDOW
        )
        self._lines: queue.SimpleQueue[str] = queue.SimpleQueue()
        assert self._proc.stdout is not None
        threading.Thread(target=self._read, args=(self._proc.stdout,), daemon=True).start()
        log.info('started pid %s', self._proc.pid)

    def _read(self, out: IO[str]) -> None:
        for line in out:
            if line.strip():
                self._lines.put(line)
        self._lines.put('')

    @property
    def running(self) -> bool:
        return self._proc.poll() is None

    def tell(self, message: Message) -> None:
        assert self._proc.stdin is not None
        self._proc.stdin.write(json.dumps(message) + '\n')
        self._proc.stdin.flush()

    def ask(self, message: Message, seconds: float) -> Message:
        self.tell(message)
        try:
            line = self._lines.get(timeout=seconds)
        except queue.Empty as exc:
            raise ProgramError(f'no answer in {seconds:.0f}s') from exc
        if not line:
            raise ProgramError('it closed')
        return json.loads(line)

    def close(self) -> None:
        """End it: closing its input is how a stdio server is told to stop."""
        assert self._proc.stdin is not None
        try:
            self._proc.stdin.close()
        except OSError as exc:
            log.info('its input was already closed: %s', exc)
        try:
            self._proc.wait(CLOSE_SECONDS)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            self._proc.wait()
        log.info('closed pid %s', self._proc.pid)


class Shared:
    """The program, started when needed."""

    def __init__(self, command: Sequence[str], *, idle: float = IDLE_SECONDS, reply: float = REPLY_SECONDS) -> None:
        self._command = tuple(command)
        self._idle = idle
        self._reply = reply
        self._lock = threading.Lock()
        self._copy: _Copy | None = None
        self._hello: Message = {}
        self._used = 0.0

    def answer(self, message: Message) -> Message | None:
        """The program's reply, or None for a message that gets none."""
        if 'id' not in message or 'method' not in message:
            # Only `initialized` and cancellations: the first is sent by _start, and calls run one at a time.
            return None
        with self._lock:
            try:
                copy = self._ready()
                reply = self._welcome(message) if message['method'] == 'initialize' else copy.ask(message, self._reply)
            except (ProgramError, OSError, ValueError) as exc:
                log.warning('%s failed: %s', message['method'], exc)
                self._drop()
                return _error(message, f'{self._command[0]} did not answer: {exc}')
            finally:
                self._used = time.monotonic()
        return reply

    def close_if_idle(self) -> None:
        with self._lock:
            if self._copy is not None and time.monotonic() - self._used >= self._idle:
                self._drop()

    def close(self) -> None:
        with self._lock:
            self._drop()

    def _ready(self) -> _Copy:
        if self._copy is not None and self._copy.running:
            return self._copy
        self._drop()
        self._copy = _Copy(self._command)
        params = {
            'protocolVersion': VERSIONS[0],
            'capabilities': {},
            'clientInfo': {'name': 'mcp_share', 'version': '1'},
        }
        reply = self._copy.ask({'jsonrpc': '2.0', 'id': 0, 'method': 'initialize', 'params': params}, self._reply)
        if 'result' not in reply:
            raise ProgramError(f'it refused the handshake: {reply.get("error")}')
        self._hello = reply['result']
        self._copy.tell({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        return self._copy

    def _welcome(self, message: Message) -> Message:
        """The program shakes hands once; each session gets that answer in the version it asked for."""
        asked = message.get('params', {}).get('protocolVersion')
        version = asked if asked in VERSIONS else self._hello['protocolVersion']
        return {'jsonrpc': '2.0', 'id': message['id'], 'result': {**self._hello, 'protocolVersion': version}}

    def _drop(self) -> None:
        if self._copy is not None:
            self._copy.close()
            self._copy = None


def _error(message: Message, text: str) -> Message:
    return {'jsonrpc': '2.0', 'id': message['id'], 'error': {'code': INTERNAL_ERROR, 'message': text}}


class SharedServer(ThreadingHTTPServer):
    """The HTTP side, on 127.0.0.1 only."""

    daemon_threads = True
    # On Windows, reuse would let a second program listen on the same port.
    allow_reuse_address = sys.platform != 'win32'

    def __init__(self, port: int, token: str, shared: Shared) -> None:
        super().__init__(('127.0.0.1', port), _Handler)
        self.expected = f'Bearer {token}'.encode()
        self.shared = shared

    def handle_error(self, request: Any, client_address: Any) -> None:
        """A client that exits resets its connection. That is normal, so it gets no traceback in the log."""
        if not isinstance(sys.exception(), ConnectionError):
            super().handle_error(request, client_address)


class _Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    @property
    def _owner(self) -> SharedServer:
        assert isinstance(self.server, SharedServer)
        return self.server

    def do_POST(self) -> None:
        size = self.headers.get('content-length', '')
        if not size.isdigit() or int(size) > LARGEST_BODY:
            self.close_connection = True
            self._send(HTTPStatus.BAD_REQUEST)
            return
        body = self.rfile.read(int(size))
        if not self._allowed():
            return
        try:
            message = json.loads(body)
        except ValueError:
            message = None
        if self.path != '/mcp':
            self._send(HTTPStatus.NOT_FOUND)
        elif not isinstance(message, dict):
            self._send(HTTPStatus.BAD_REQUEST)
        else:
            reply = self._owner.shared.answer(message)
            self._send(HTTPStatus.ACCEPTED if reply is None else HTTPStatus.OK, reply)

    def do_GET(self) -> None:
        # The program sends nothing unprompted, so there is no stream to offer.
        if self._allowed():
            self._send(HTTPStatus.METHOD_NOT_ALLOWED)

    def do_DELETE(self) -> None:
        self.do_GET()

    def _allowed(self) -> bool:
        given = self.headers.get('authorization', '').encode()
        if hmac.compare_digest(given, self._owner.expected):
            return True
        self._send(HTTPStatus.UNAUTHORIZED)
        return False

    def _send(self, status: HTTPStatus, reply: Message | None = None) -> None:
        body = b'' if reply is None else json.dumps(reply).encode()
        self.send_response(status)
        if body:
            self.send_header('content-type', 'application/json')
        self.send_header('content-length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_request(self, code: int | str = '-', size: int | str = '-') -> None:
        """One line per call would only fill the log."""


def _close_when_idle(shared: Shared) -> None:
    while True:
        time.sleep(IDLE_SECONDS / 20)
        shared.close_if_idle()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description='Share one stdio MCP server over HTTP on 127.0.0.1.')
    ap.add_argument('--port', type=int, required=True)
    ap.add_argument('command', nargs='+', help='the stdio server, after --')
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format='%(asctime)s mcp_share: %(message)s')
    token = os.environ.get('MCP_BEARER_TOKEN', '')
    if not token:
        ap.error('MCP_BEARER_TOKEN must be set')
    shared = Shared(args.command)
    threading.Thread(target=_close_when_idle, args=(shared,), daemon=True).start()
    with SharedServer(args.port, token, shared) as server:
        try:
            server.serve_forever()
        finally:
            shared.close()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
