"""Hide secrets in shell commands before anyone reads them."""

from __future__ import annotations

import re


HIDDEN = '<redacted>'
_NAME = r'[\w.-]*(?:token|secret|passw(?:or)?d|passphrase|pwd|api[_-]?key|access[_-]?key|private[_-]?key|credential|cookie|auth)[\w.-]*'
_VALUE = r'(?:"[^"]*"|\'[^\']*\'|[^\s"\'&|;,}]+)'
_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r'-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)', re.DOTALL), HIDDEN),
    (re.compile(r'(?i)\b(bearer|basic)\s+[\w.~+/=-]{8,}'), rf'\1 {HIDDEN}'),
    (re.compile(r'(\w+://)[^\s/@]+@'), rf'\1{HIDDEN}@'),
    # NAME=value, "name": "value" and name: value
    (re.compile(rf'(?i)({_NAME}["\']?\s*[=:]\s*)(?!<redacted>|bearer\b|basic\b){_VALUE}'), rf'\1{HIDDEN}'),
    # --password value
    (re.compile(rf'(?i)(--?{_NAME}\s+)(?!-|<redacted>){_VALUE}'), rf'\1{HIDDEN}'),
    (re.compile(r'(?<=\s)(-u\s+[^\s:]+:)\S+'), rf'\1{HIDDEN}'),
    (re.compile(r'\b(?:gh[a-z]_|github_pat_|sk-|pk-|xox[a-z]-|glpat-|npm_|hf_|AIza|AKIA|ASIA)[\w-]{10,}'), HIDDEN),
    (re.compile(r'\beyJ[\w-]+\.[\w-]+\.[\w-]*'), HIDDEN),
    # Long runs mixing letters and digits, except the hex of a git commit or hash.
    (re.compile(r'\b(?![0-9a-fA-F-]+\b)(?=[\w]*\d)(?=[\w]*[a-z])(?=[\w]*[A-Z])\w{32,}\b'), HIDDEN),
)


def redact(command: str) -> str:
    for pattern, replacement in _RULES:
        command = pattern.sub(replacement, command)
    return command
