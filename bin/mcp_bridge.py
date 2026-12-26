"""Connect a stdio-only MCP client to a served server. Never starts one.

Claude Desktop only accepts servers it launches itself, so it launches this: it
passes messages between stdin/stdout and the server's URL. While the server is
down it waits, then answers with an error. Standard library only.

Usage: python mcp_bridge.py <job.json>   (the file sync writes for serve_host.py)
"""

from __future__ import annotations

import http.client
import io
import json
import logging
import os
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import IO, Any
from urllib.parse import urlsplit


__all__ = ['Bridge', 'main']

CONNECT_SECONDS = 60.0
RETRY_SECONDS = 1.0
LONGEST_RETRY_SECONDS = 30.0
REPLY_SECONDS = 900.0
STREAM_SECONDS = 3600.0
INTERNAL_ERROR, METHOD_NOT_FOUND = -32603, -32601

log = logging.getLogger('mcp_bridge')

type Message = dict[str, Any]


class SessionLostError(Exception):
    """The server no longer knows this session: it restarted, or the session timed out."""


class ServerError(Exception):
    """The server could not be reached or refused the message."""


def _events(response: http.client.HTTPResponse) -> Iterator[Message]:
    """The messages in a reply, which is one JSON body or an event stream."""
    if 'text/event-stream' not in (response.getheader('content-type') or ''):
        body = response.read()
        if body.strip():
            yield json.loads(body)
        return
    data: list[str] = []
    for raw in response:
        line = raw.decode('utf-8').rstrip('\r\n')
        if line.startswith('data:'):
            data.append(line[5:].removeprefix(' '))
        elif not line and data:
            text, data = '\n'.join(data), []
            if text.strip():
                yield json.loads(text)


class Bridge:
    """One client's connection to one server."""

    def __init__(self, url: str, headers: dict[str, str], out: IO[str]) -> None:
        self._url = urlsplit(url)
        self._headers = {**headers, 'content-type': 'application/json'}
        self._out = out
        self._out_lock = threading.Lock()
        self._session_lock = threading.Lock()
        self._session: dict[str, str] = {}
        self._hello: Message | None = None

    def handle(self, message: Message) -> None:
        """Pass one client message on, and its replies back."""
        method = message.get('method')
        if method == 'server/discover':
            # Sessions keep browsers apart; without this method the client uses the handshake that has them.
            self._fail(message, METHOD_NOT_FOUND, 'Method not found')
            return
        try:
            if method == 'initialize':
                self._hello = message
                self._session = self._open_session(self._emit)
            else:
                self._forward(message)
        except (ServerError, SessionLostError, OSError, http.client.HTTPException, ValueError) as exc:
            log.warning('%s failed: %s', method, exc)
            self._fail(message, INTERNAL_ERROR, f'MCP server at {self._url.netloc} did not answer: {exc}')

    def listen(self) -> None:
        """Relay what the server sends unprompted. The open stream also keeps the session alive."""
        delay = RETRY_SECONDS
        while True:
            session, started = self._session, time.monotonic()
            try:
                self._stream(session)
            except (ServerError, SessionLostError, OSError, http.client.HTTPException, ValueError) as exc:
                log.info('stream ended: %s', exc)
            lasted = time.monotonic() - started
            delay = RETRY_SECONDS if lasted > LONGEST_RETRY_SECONDS else min(delay * 2, LONGEST_RETRY_SECONDS)
            time.sleep(delay)

    def _stream(self, session: dict[str, str]) -> None:
        try:
            for message in self._send('GET', None, session):
                self._emit(message)
        except SessionLostError:
            # The server restarted while the client was idle.
            self._reopen(session)

    def close(self) -> None:
        """Tell the server the session is over."""
        try:
            list(self._send('DELETE', None, self._session, wait=0))
        except (ServerError, SessionLostError, OSError, http.client.HTTPException, ValueError) as exc:
            log.info('session not closed: %s', exc)

    def _forward(self, message: Message) -> None:
        used = self._session
        try:
            self._exchange(message, used)
        except SessionLostError:
            self._reopen(used)
            self._exchange(message, self._session)

    def _exchange(self, message: Message, session: dict[str, str]) -> None:
        answered = False
        for reply in self._send('POST', message, session):
            answered |= 'method' not in reply and reply.get('id') == message.get('id')
            self._emit(reply)
        if not answered and 'id' in message and 'method' in message:
            raise ServerError('it closed the connection without a reply')

    def _reopen(self, lost: dict[str, str]) -> None:
        with self._session_lock:
            if self._session is not lost:
                return
            opened = self._open_session(lambda _reply: None)
            list(self._send('POST', {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, opened))
            self._session = opened  # only now: other threads send as soon as they see it

    def _open_session(self, deliver: Any) -> dict[str, str]:
        if self._hello is None:
            raise ServerError('the client sent no initialize')
        opened: dict[str, str] = {}
        for reply in self._send('POST', self._hello, {}, opened):
            version = reply.get('result', {}).get('protocolVersion')
            if version:
                opened['mcp-protocol-version'] = version
            deliver(reply)
        return opened

    def _send(
        self,
        verb: str,
        message: Message | None,
        session: dict[str, str],
        opened: dict[str, str] | None = None,
        wait: float | None = None,
    ) -> Iterator[Message]:
        conn = self._connect(
            CONNECT_SECONDS if wait is None else wait, STREAM_SECONDS if verb == 'GET' else REPLY_SECONDS
        )
        try:
            accept = 'text/event-stream' if verb == 'GET' else 'application/json, text/event-stream'
            body = None if message is None else json.dumps(message).encode()
            conn.request(verb, self._url.path, body, {**self._headers, **session, 'accept': accept})
            response = conn.getresponse()
            if response.status == http.HTTPStatus.NOT_FOUND and session:
                raise SessionLostError('session not found')
            if response.status >= http.HTTPStatus.BAD_REQUEST:
                raise ServerError(f'HTTP {response.status}')
            found = response.getheader('mcp-session-id')
            if opened is not None and found:
                opened['mcp-session-id'] = found
            yield from _events(response)
        finally:
            conn.close()

    def _connect(self, wait: float, timeout: float) -> http.client.HTTPConnection:
        """A connection, retried while nothing listens: nothing was sent yet, so that is safe."""
        deadline = time.monotonic() + wait
        while True:
            conn = http.client.HTTPConnection(self._url.hostname or '127.0.0.1', self._url.port, timeout=timeout)
            try:
                conn.connect()
            except ConnectionRefusedError as exc:
                if time.monotonic() >= deadline:
                    raise ServerError('it is not running') from exc
                time.sleep(RETRY_SECONDS)
            else:
                return conn

    def _emit(self, message: Message) -> None:
        with self._out_lock:
            self._out.write(json.dumps(message) + '\n')
            self._out.flush()

    def _fail(self, message: Message, code: int, text: str) -> None:
        if 'id' in message and 'method' in message:
            self._emit({'jsonrpc': '2.0', 'id': message['id'], 'error': {'code': code, 'message': text}})


def _parse(line: str) -> Message | None:
    try:
        message = json.loads(line)
    except json.JSONDecodeError:
        message = None
    if isinstance(message, dict):
        return message
    log.warning('ignored a line that is not one JSON-RPC message')
    return None


def _run(bridge: Bridge, lines: Iterator[str]) -> None:
    listening = False
    pool = ThreadPoolExecutor(max_workers=16)
    for line in lines:
        if not line.strip():
            continue
        message = _parse(line)
        if message is None:
            continue
        if 'id' in message and message.get('method') not in ('initialize', None):
            pool.submit(bridge.handle, message)
            continue
        # The handshake and notifications go in order; later requests depend on them.
        bridge.handle(message)
        if message.get('method') == 'notifications/initialized' and not listening:
            listening = True
            threading.Thread(target=bridge.listen, daemon=True).start()
    pool.shutdown(wait=False, cancel_futures=True)


def main() -> int:
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format='mcp_bridge: %(message)s')
    job = json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))
    # MCP is UTF-8 whatever the console code page is.
    lines = io.TextIOWrapper(sys.stdin.buffer, encoding='utf-8')
    out = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', newline='\n')
    bridge = Bridge(job['url'], job['headers'], out)
    _run(bridge, iter(lines.readline, ''))
    bridge.close()
    out.flush()
    # Worker threads may still wait on the server; the client has gone.
    os._exit(0)


if __name__ == '__main__':
    raise SystemExit(main())
