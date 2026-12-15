"""The workspace fingerprint: what the code looks like now, ignoring .saber/."""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

_EXCLUDE = ["--", ".", ":(exclude).saber"]


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(root), capture_output=True)


def workspace_fingerprint(root: Path) -> str:
    h = hashlib.sha256()
    head = _git(root, "rev-parse", "--verify", "-q", "HEAD")
    if head.returncode == 0:
        h.update(b"head:" + head.stdout.strip() + b"\n")
        h.update(_git(root, "diff", "HEAD", "--binary", *_EXCLUDE).stdout)
    else:
        h.update(b"head:nohead\n")
        h.update(_git(root, "diff", "--cached", "--binary", *_EXCLUDE).stdout)
        h.update(_git(root, "diff", "--binary", *_EXCLUDE).stdout)
    untracked = _git(root, "ls-files", "-o", "--exclude-standard", "-z", *_EXCLUDE).stdout
    for rel in sorted(p for p in untracked.split(b"\0") if p):
        p = Path(root) / rel.decode()
        h.update(b"untracked:" + rel + b"\n")
        if p.is_file():
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()
