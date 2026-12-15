"""The workspace fingerprint: the content of the working tree, ignoring .saber/.

It is the git tree id of every tracked and untracked (not ignored) file as it is on disk, built in
a throwaway copy of the index. Committing verified code therefore does not change it, while any
edit, new file or deletion does. The real index is never touched.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def _git(root: Path, env: dict, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=str(root), capture_output=True, env=env)


def workspace_fingerprint(root: Path) -> str:
    rel = subprocess.run(["git", "rev-parse", "--git-path", "index"],
                         cwd=str(root), capture_output=True, text=True).stdout.strip()
    real_index = os.path.join(str(root), rel) if rel else ""
    with tempfile.TemporaryDirectory(prefix="saber-index-") as tmp:
        index = os.path.join(tmp, "index")
        if real_index and os.path.exists(real_index):
            shutil.copyfile(real_index, index)  # reuses git's stat cache: fast on big repos
        env = dict(os.environ, GIT_INDEX_FILE=index)
        _git(root, env, "rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", ".saber")
        add = _git(root, env, "add", "-A", "--", ".", ":(exclude).saber")
        tree = _git(root, env, "write-tree")
        if add.returncode != 0 or tree.returncode != 0:
            raise RuntimeError("git could not fingerprint the workspace: "
                               + (add.stderr or tree.stderr).decode(errors="replace").strip())
        return tree.stdout.decode().strip()
