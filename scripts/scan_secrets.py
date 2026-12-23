#!/usr/bin/env python3
"""Scan the repo for things that must never be published.

Looks for API keys and tokens, private keys, broker account numbers, IP
addresses, personal email addresses and local paths. Run it before every
push, and before the repo is ever made public:

    python scripts/scan_secrets.py

Exits 1 and lists each hit if anything is found.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", ".venv", "venv", "build", "dist", "__pycache__", ".pytest_cache"}
SKIP_SUFFIXES = {".png", ".gif", ".jpg", ".jpeg", ".ico", ".pdf", ".whl", ".zip"}

PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|github_pat_[A-Za-z0-9_]{30,}"),
    "Slack token or webhook": re.compile(r"xox[abprs]-[A-Za-z0-9-]{10,}|hooks\.slack\.com/services/T[A-Z0-9]+/"),
    "Discord webhook": re.compile(r"discord(?:app)?\.com/api/webhooks/\d+/[A-Za-z0-9_-]{20,}"),
    "Telegram bot token": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    "Alpaca key id": re.compile(r"\b[PA]K[A-Z0-9]{18,}\b"),
    "Stripe or similar secret key": re.compile(r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{16,}\b"),
    "IB account number": re.compile(r"\b(?:U|DU|F|DF|I)\d{6,8}\b"),
    "IPv4 address": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    "email address": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "local home path": re.compile(r"(?:/Users/|/home/)[A-Za-z0-9._-]+/"),
    "assigned secret": re.compile(
        r"(?i)\b(?:password|passwd|secret|token|api_key|apikey)\b\s*[:=]\s*['\"]?(?!\$\{)[A-Za-z0-9/+_\-]{16,}"
    ),
}

# Fine to publish.
ALLOWED = [
    re.compile(r"\b(?:127\.0\.0\.1|0\.0\.0\.0)\b"),
    re.compile(r"@example\.(?:com|org|net)\b"),
    re.compile(r"noreply@[A-Za-z0-9.-]+"),
    re.compile(r"\b(?:U|DU|F|DF|I)0{6,8}\b"),  # all-zero placeholder accounts in tests
]

# Optional, never committed: a file of your own private words (one per line:
# account names, project names, hostnames) that must not appear in the repo.
# Lines starting with "allow:" are regexes for text that may stay.
PRIVATE_WORDS_FILE = ROOT / ".scan-private-words"


def load_private_words() -> None:
    if not PRIVATE_WORDS_FILE.exists():
        return
    words = []
    for line in PRIVATE_WORDS_FILE.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("allow:"):
            ALLOWED.append(re.compile(line[len("allow:"):].strip()))
        else:
            words.append(re.escape(line))
    if words:
        PATTERNS["private word"] = re.compile("(?i)" + "|".join(words))


def files() -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=ROOT, capture_output=True, text=True, check=True)
        paths = [ROOT / p for p in out.stdout.splitlines() if p]
    except (OSError, subprocess.CalledProcessError):
        paths = [p for p in ROOT.rglob("*") if p.is_file()]
    return [
        p for p in paths
        if p.is_file() and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS) and p.suffix.lower() not in SKIP_SUFFIXES
    ]


def scan_text(text: str) -> list[tuple[int, str, str]]:
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        cleaned = line
        for allowed in ALLOWED:
            cleaned = allowed.sub("", cleaned)
        for label, pattern in PATTERNS.items():
            match = pattern.search(cleaned)
            if match:
                hits.append((lineno, label, match.group(0)[:12] + "..."))
    return hits


def main() -> int:
    load_private_words()
    me = Path(__file__).resolve()
    found = 0
    for path in files():
        if path.resolve() in (me, PRIVATE_WORDS_FILE.resolve()):
            continue  # this file names the patterns it looks for
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for lineno, label, snippet in scan_text(text):
            found += 1
            print(f"{path.relative_to(ROOT)}:{lineno}: {label}: {snippet}")
    if found:
        print(f"\n{found} possible secret(s) or private detail(s) found. Fix them, or add a narrow ALLOWED entry if it's a false positive.")
        return 1
    print("secrets scan: clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
