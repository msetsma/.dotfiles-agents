"""Call one tool of Argus's read-only MCP server and print its answer.

    python argus_mcp.py                                  list the tools
    python argus_mcp.py find_history_events '{"limit":50}'

Exit 1 when Argus answers with an error, such as AI access being off.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


ARGUS = Path(os.environ.get('ARGUS_EXE', r'C:\Program Files\Argus\argus.exe'))
TIMEOUT_S = 60


def request(method: str, params: dict[str, object]) -> str:
    hello = {
        'protocolVersion': '2025-06-18',
        'capabilities': {},
        'clientInfo': {'name': 'argus-diagnostics', 'version': '1'},
    }
    messages = (
        {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': hello},
        {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
        {'jsonrpc': '2.0', 'id': 2, 'method': method, 'params': params},
    )
    return ''.join(json.dumps(message) + '\n' for message in messages)


def describe(tool: dict[str, Any]) -> str:
    names = ', '.join(tool['inputSchema'].get('properties', {}))
    return f'{tool["name"]}({names}): {tool["description"]}'


def answer(stdout: str) -> tuple[bool, str]:
    """Return whether the call worked, and its text."""
    replies = [json.loads(line) for line in stdout.splitlines() if line.strip()]
    reply = next((r for r in replies if r.get('id') == 2), None)
    if reply is None:
        return False, 'Argus closed the connection without an answer.'
    if 'error' in reply:
        return False, str(reply['error'].get('message', reply['error']))
    result = reply['result']
    if 'tools' in result:
        return True, '\n'.join(map(describe, result['tools']))
    text = '\n'.join(part.get('text', '') for part in result.get('content', []))
    return not result.get('isError', False), text


def main(args: list[str]) -> int:
    if not ARGUS.is_file():
        sys.stderr.write(f'Argus is not at {ARGUS}. Set ARGUS_EXE to its path.\n')
        return 1
    try:
        arguments = json.loads(args[1]) if len(args) > 1 else {}
    except json.JSONDecodeError as error:
        sys.stderr.write(f'The tool arguments are not JSON: {error}\n')
        return 1
    message = request('tools/call', {'name': args[0], 'arguments': arguments}) if args else request('tools/list', {})
    done = subprocess.run(
        [str(ARGUS), '--mcp'], input=message, capture_output=True, encoding='utf-8', timeout=TIMEOUT_S, check=False
    )
    worked, text = answer(done.stdout)
    (sys.stdout if worked else sys.stderr).write(text + '\n')
    return 0 if worked else 1


if __name__ == '__main__':
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding='utf-8')
    raise SystemExit(main(sys.argv[1:]))
