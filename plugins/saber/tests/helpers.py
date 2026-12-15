"""Shared test helpers: a throwaway git repo and the import path for saberlib."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PLUGIN = Path(__file__).resolve().parent.parent
SCRIPTS = PLUGIN / "scripts"
SABER_PY = SCRIPTS / "saber.py"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    ).stdout


def make_repo(commit: bool = True) -> Path:
    root = Path(tempfile.mkdtemp(prefix="saber-test-")).resolve()
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    git(root, "config", "commit.gpgsign", "false")
    if commit:
        write(root, "README.md", "sample\n")
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "init")
    return root


def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    return p


def symlink_or_skip(test, link: Path, target: Path) -> None:
    """Windows makes symlinks only with Developer Mode or admin rights."""
    try:
        link.symlink_to(target)
    except OSError:
        test.skipTest("symlinks are not available here")


def run_cli(root: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
    env = dict(os.environ)
    if sys.platform == "win32" and shutil.which("bash"):
        env["SABER_SHELL"] = shutil.which("bash")  # what the launcher sets on Windows
    return subprocess.run(
        [sys.executable, "-I", str(SABER_PY), *args],
        cwd=root, input=stdin, capture_output=True, text=True, env=env,
    )
