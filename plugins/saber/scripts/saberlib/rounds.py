"""Round lifecycle: init, spec, approve, check_criteria, close, status."""
from __future__ import annotations

import fnmatch
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .state import (
    SaberError, active_round, criteria_ids, load_config, next_index, round_dir,
    runner_manifest, saber_dir, sha256_file, valid_round_id, write_json,
)


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def init(root: Path, config: dict, force: bool = False) -> Path:
    rid = active_round(root)
    if rid is not None:
        raise SaberError(f"round {rid} is open: the config changes only between rounds "
                         "(the user may edit .saber/config.json by hand)")
    p = saber_dir(root) / "config.json"
    if p.exists() and not force:
        raise SaberError(".saber/config.json already exists (use --force to replace it)")
    write_json(p, config)
    return p


def _require_active(root: Path) -> str:
    rid = active_round(root)
    if rid is None:
        raise SaberError("no active round: start one with /saber:spec")
    return rid


def spec(root: Path, rid: str, issue_file: Path, criteria_file: Path) -> Path:
    if not valid_round_id(rid):
        raise SaberError(f"bad round id {rid!r}: use lowercase letters, digits and '-'")
    current = active_round(root)
    if current is not None and current != rid:
        raise SaberError(f"round {current} is already open: close it with /saber:close first")
    d = round_dir(root, rid)
    if (d / "criteria.lock").exists():
        raise SaberError(f"round {rid} is already approved: its criteria are frozen")
    if (d / "closed.json").exists():
        raise SaberError(f"round {rid} was closed: pick a new id")
    issue_file, criteria_file = Path(issue_file), Path(criteria_file)
    if not issue_file.is_absolute():
        issue_file = root / issue_file
    if not criteria_file.is_absolute():
        criteria_file = root / criteria_file
    for f in (issue_file, criteria_file):
        if not f.is_file():
            raise SaberError(f"missing draft file: {f}")
    text = criteria_file.read_text()
    if not criteria_ids(text, rid):
        raise SaberError(f"criteria carry no #{rid}/C<n> tag")
    d.mkdir(parents=True, exist_ok=True)
    (d / "issue.md").write_text(issue_file.read_text())
    (d / "criteria.md").write_text(text)
    (d / "oracle").mkdir(exist_ok=True)
    issue_file.unlink()
    criteria_file.unlink()
    (saber_dir(root) / "active").write_text(rid + "\n")
    return d


def approve(root: Path) -> str:
    rid = _require_active(root)
    d = round_dir(root, rid)
    lock = d / "criteria.lock"
    if lock.exists():
        raise SaberError(f"round {rid} is already approved")
    h = sha256_file(d / "criteria.md")
    snapshot_contract(root, d / "contract")
    write_json(d / "runner.lock", runner_manifest(root))
    lock.write_text(h + "\n")
    return h


SNAPSHOT_FILE_MAX = 1_000_000
SNAPSHOT_TOTAL_MAX = 20_000_000


def snapshot_contract(root: Path, dest: Path) -> list:
    """Copy the files matching config.contract into dest, so the Oracle reads what was approved."""
    globs = load_config(root).get("contract") or []
    ls = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z", "--", ".", ":(exclude).saber"],
        cwd=str(root), capture_output=True,
    ).stdout
    copied, total = [], 0
    for rel in sorted(r.decode() for r in ls.split(b"\0") if r):
        src = root / rel
        if not any(fnmatch.fnmatch(rel, g) for g in globs) or not src.is_file() or src.is_symlink():
            continue
        size = src.stat().st_size
        if size > SNAPSHOT_FILE_MAX or total + size > SNAPSHOT_TOTAL_MAX:
            continue
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(src.read_bytes())
        copied.append(rel)
        total += size
    return copied


def check_criteria(root: Path) -> str:
    rid = _require_active(root)
    d = round_dir(root, rid)
    lock = d / "criteria.lock"
    if not lock.exists():
        raise SaberError(f"criteria of {rid} are not approved: the user runs /saber:approve")
    h = sha256_file(d / "criteria.md")
    if h != lock.read_text().strip():
        raise SaberError(f"criteria of {rid} changed after approval")
    return h


def close(root: Path, mode: str, reason: str) -> Path:
    if mode not in ("done", "abandon"):
        raise SaberError("close mode must be 'done' or 'abandon'")
    rid = _require_active(root)
    if mode == "done":
        from .gate import release_check
        ok, why = release_check(root)
        if not ok:
            raise SaberError(f"cannot close {rid} as done: {why}")
    p = round_dir(root, rid) / "closed.json"
    write_json(p, {"mode": mode, "reason": reason, "at": now()})
    (saber_dir(root) / "active").unlink()
    return p


def last_verdict(root: Path, rid: str):
    vdir = round_dir(root, rid) / "verdicts"
    n = next_index(vdir) - 1
    if n < 1:
        return None
    return json.loads((vdir / f"{n}.json").read_text())


def status(root: Path) -> str:
    rid = active_round(root)
    if rid is None:
        return "SABER: no active round."
    d = round_dir(root, rid)
    ids = criteria_ids((d / "criteria.md").read_text(), rid)
    lines = [f"SABER round {rid}", "criteria: " + ", ".join(f"C{n}" for n in ids)]
    try:
        check_criteria(root)
        lines.append("criteria: approved and unchanged")
    except SaberError as e:
        lines.append("criteria: not approved" if "not approved" in str(e) else f"criteria: {e}")
    lines.append("oracle bundle: " + ("frozen" if (d / "oracle.lock").exists() else "not frozen"))
    v = last_verdict(root, rid)
    if v is None:
        lines.append("last verdict: none")
    else:
        lines.append(f"last verdict: {v['result']} at {v['at']}")
        for c in v["checks"]:
            first = c["detail"].splitlines()[0] if c["detail"] else ""
            lines.append(f"  {'ok  ' if c['ok'] else 'FAIL'} {c['name']}: {first}")
        lines.extend(f"  NOTE {n}" for n in v.get("notes", []))
        from .gate import release_check
        ok, why = release_check(root)
        lines.append("release: open" if ok else f"release: closed ({why})")
    return "\n".join(lines)

