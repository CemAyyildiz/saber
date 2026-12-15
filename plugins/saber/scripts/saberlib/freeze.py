"""Freeze the Oracle's bundle: check it, then lock its manifest."""
from __future__ import annotations

import shutil

from .rounds import check_criteria
from .state import (
    SaberError, active_round, bundle_manifest, criteria_ids, load_config,
    manifest_hash, next_index, round_dir, write_json,
)


def _reject(d, reason: str):
    oracle = d / "oracle"
    rejected = d / "rejected"
    rejected.mkdir(exist_ok=True)
    shutil.move(str(oracle), str(rejected / str(next_index(rejected))))
    oracle.mkdir()
    raise SaberError(f"halt:{reason}")


def freeze(root) -> dict:
    rid = active_round(root)
    if rid is None:
        raise SaberError("no active round")
    d = round_dir(root, rid)
    if (d / "oracle.lock").exists():
        raise SaberError("halt:already-frozen")
    try:
        check_criteria(root)
    except SaberError as e:
        raise SaberError(f"halt:criteria ({e})") from e
    oracle = d / "oracle"
    oracle.mkdir(exist_ok=True)
    links = [p for p in oracle.rglob("*") if p.is_symlink()]
    if links:
        _reject(d, f"symlink:{links[0].relative_to(oracle).as_posix()}")
    files = bundle_manifest(oracle)
    if not files:
        raise SaberError("halt:empty")
    deny = set(load_config(root)["bundle_denylist"])
    for rel in files:
        name = rel.rsplit("/", 1)[-1]
        if name in deny:
            _reject(d, f"denylist:{name}")
    wanted = criteria_ids((d / "criteria.md").read_text(), rid)
    text = "\n".join((oracle / rel).read_text(errors="replace") for rel in files)
    covered = set(criteria_ids(text, rid))
    missing = [f"C{n}" for n in wanted if n not in covered]
    if missing:
        _reject(d, "uncovered:" + ",".join(missing))
    h = manifest_hash(files)
    write_json(d / "oracle.lock", {"hash": h, "files": files})
    return {"status": "frozen", "hash": h, "files": files}
