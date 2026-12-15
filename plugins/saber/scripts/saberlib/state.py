"""Paths, config, hashing and small parsers shared by every SABER command."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from pathlib import Path

DEFAULT_DENYLIST = ["conftest.py", "setup.py", "__init__.py", "package.json"]
CONFIG_DEFAULTS = {
    "contract": [],
    "builder_test": None,
    "oracle_test": None,
    "service": None,
    "bundle_denylist": DEFAULT_DENYLIST,
}
# Files that change how a test runner collects or skips tests. A change after approval is not
# refused (it can be legitimate) but every verdict reports it.
RUNNER_CONFIG = [
    "conftest.py", "pytest.ini", "pyproject.toml", "setup.cfg", "tox.ini", "package.json",
    "jest.config.*", "vitest.config.*", "vite.config.*", ".mocharc*", "babel.config.*",
    "tsconfig*.json", "karma.conf.*", "phpunit.xml*", "Cargo.toml", "go.mod", "pom.xml",
    "build.gradle*",
]
_ROUND_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


class SaberError(Exception):
    """A refusal or failure that the CLI reports as `saber: <message>`."""


def repo_root(cwd: str | Path) -> Path:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(cwd), capture_output=True, text=True,
        )
    except OSError as e:
        raise SaberError(f"git is not available: {e}") from e
    if out.returncode != 0:
        raise SaberError("not inside a git repository")
    return Path(out.stdout.strip()).resolve()


def saber_dir(root: Path) -> Path:
    return root / ".saber"


def load_config(root: Path) -> dict:
    cfg = dict(CONFIG_DEFAULTS)
    p = saber_dir(root) / "config.json"
    if p.exists():
        try:
            data = json.loads(p.read_text())
        except ValueError as e:
            raise SaberError(f"bad .saber/config.json: {e}") from e
        if not isinstance(data, dict):
            raise SaberError("bad .saber/config.json: not an object")
        cfg.update(data)
    return cfg


def active_round(root: Path) -> str | None:
    p = saber_dir(root) / "active"
    if not p.exists():
        return None
    rid = p.read_text().strip()
    if not valid_round_id(rid):
        raise SaberError(f"bad .saber/active: {rid!r}")
    return rid


def round_dir(root: Path, rid: str) -> Path:
    if not valid_round_id(rid):
        raise SaberError(f"bad round id: {rid!r}")
    return saber_dir(root) / "rounds" / rid


def valid_round_id(rid: str) -> bool:
    return bool(_ROUND_ID.match(rid))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(p: Path) -> str:
    return sha256_bytes(Path(p).read_bytes())


def bundle_manifest(d: Path) -> dict:
    d = Path(d)
    if not d.is_dir():
        return {}
    files = {}
    for p in sorted(d.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            files[p.relative_to(d).as_posix()] = sha256_file(p)
    return files


def manifest_hash(m: dict) -> str:
    return sha256_bytes(json.dumps(m, sort_keys=True).encode())


def tag_pattern(rid: str) -> re.Pattern:
    return re.compile(r"#" + re.escape(rid) + r"/C(\d+)\b")


def criteria_ids(text: str, rid: str) -> list:
    return sorted({int(n) for n in tag_pattern(rid).findall(text)})


def next_index(d: Path) -> int:
    d = Path(d)
    nums = [int(p.stem) for p in d.iterdir() if p.stem.isdigit()] if d.is_dir() else []
    return max(nums, default=0) + 1


def runner_manifest(root: Path) -> dict:
    """relpath -> sha256 of every test-runner config file outside .saber/."""
    import fnmatch
    ls = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z", "--", ".", ":(exclude).saber"],
        cwd=str(root), capture_output=True,
    ).stdout
    out = {}
    for rel in sorted(r.decode() for r in ls.split(b"\0") if r):
        name = rel.rsplit("/", 1)[-1]
        p = Path(root) / rel
        if any(fnmatch.fnmatch(name, g) for g in RUNNER_CONFIG) and p.is_file():
            out[rel] = sha256_file(p)
    return out


def write_json(p: Path, data: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
