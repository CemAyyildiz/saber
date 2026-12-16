"""The deterministic gate: run both test sets, write a verdict, and check release."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from .fingerprint import workspace_fingerprint
from .rounds import check_criteria, last_verdict, now
from .state import (
    SaberError, active_round, bundle_manifest, criteria_ids, load_config,
    manifest_hash, next_index, round_dir, runner_manifest, sha256_file, write_json,
)

TAIL = 4000
SERVICE_WAIT = 60
TEST_TIMEOUT = 1800


def _check(name: str, ok: bool, detail: str) -> dict:
    return {"name": name, "ok": ok, "detail": detail}


def _lock_hash(d) -> str | None:
    p = d / "oracle.lock"
    if not p.exists():
        return None
    return json.loads(p.read_text())["hash"]


def find_git_bash(which=shutil.which, isfile=os.path.isfile):
    """Git for Windows' bash, found next to git (cmd/, bin/ or mingw64/bin/). Never WSL's bash."""
    git = which("git")
    if not git:
        return None
    d = os.path.dirname(git)
    for _ in range(3):
        for rel in ("bin/bash.exe", "usr/bin/bash.exe"):
            cand = d + "/" + rel
            if isfile(cand):
                return cand
        d = os.path.dirname(d)
    return None


def shell_argv(cmd: str, platform: str = sys.platform, env=None, find=find_git_bash) -> tuple:
    """How to run a config command: through bash everywhere (the commands are written in POSIX
    shell). On Windows that is Git Bash, from the launcher or found next to git."""
    env = os.environ if env is None else env
    if platform == "win32":
        bash = env.get("SABER_SHELL") or find()
        if bash:
            return [bash, "-c", cmd], False
    return cmd, True


def bundle_arg(bundle_dir, platform: str = sys.platform) -> str:
    """{bundle} in a command: forward slashes on Windows, which both bash and Windows tools read."""
    return bundle_dir.as_posix() if platform == "win32" else str(bundle_dir)


def spawn_kwargs(platform: str = sys.platform) -> dict:
    if platform == "win32":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)}
    return {"start_new_session": True}


def kill_argv(pid: int) -> list:
    return ["taskkill", "/PID", str(pid), "/T", "/F"]


def _run(cmd: str, root, env=None) -> tuple:
    args, shell = shell_argv(cmd)
    try:
        r = subprocess.run(args, shell=shell, cwd=str(root), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env, timeout=TEST_TIMEOUT)
    except subprocess.TimeoutExpired:
        return False, f"timed out after {TEST_TIMEOUT}s"
    out = (r.stdout + r.stderr)[-TAIL:]
    return r.returncode == 0, f"exit {r.returncode}\n{out}"


def _builder_coverage(root, rid: str, wanted: list) -> dict:
    ls = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z", "--", ".", ":(exclude).saber"],
        cwd=str(root), capture_output=True,
    ).stdout
    found = set()
    for rel in ls.split(b"\0"):
        p = root / rel.decode()
        if rel and p.is_file() and p.stat().st_size < 2_000_000:
            found.update(criteria_ids(p.read_text(errors="replace"), rid))
    missing = [f"C{n}" for n in wanted if n not in found]
    if missing:
        return _check("builder_coverage", False, "no Builder test tagged " + ", ".join(missing))
    return _check("builder_coverage", True, "every criterion has a Builder test")


def _answers(url: str, timeout: float = 2) -> bool:
    """True when anything answers at url with a status below 500."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status < 500
    except urllib.error.HTTPError as e:
        return e.code < 500
    except (urllib.error.URLError, OSError, ValueError):
        return False


def _wait_ready(url: str, proc) -> bool:
    deadline = time.time() + SERVICE_WAIT
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        if _answers(url):
            return True
        time.sleep(0.3)
    return False


def _stop(proc) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(kill_argv(proc.pid), capture_output=True)  # the whole tree, like killpg
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
        proc.wait(timeout=10)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _oracle_test(root, cfg: dict, bundle_dir) -> dict:
    cmd = cfg.get("oracle_test")
    if not cmd:
        return _check("oracle_test", False, "oracle_test is not configured: run /saber:init")
    cmd = cmd.replace("{bundle}", bundle_arg(bundle_dir))
    service = cfg.get("service")
    if not service:
        ok, detail = _run(cmd, root)
        return _check("oracle_test", ok, detail)
    if _answers(service["url"], timeout=1):
        # Testing a server we did not start would judge someone else's code.
        return _check("oracle_test", False,
                      f"something already answers at {service['url']}: stop it, or point "
                      "service.url in .saber/config.json at a free port")
    env = dict(os.environ, SABER_URL=service["url"])
    port = urllib.parse.urlparse(service["url"]).port
    if port:
        env["PORT"] = str(port)
    args, shell = shell_argv(service["start"], env=env)
    proc = subprocess.Popen(args, shell=shell, cwd=str(root), env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            **spawn_kwargs())
    try:
        if not _wait_ready(service["url"], proc):
            return _check("oracle_test", False, f"service did not answer at {service['url']}")
        ok, detail = _run(cmd, root, env=env)
        return _check("oracle_test", ok, detail)
    finally:
        _stop(proc)


def _runner_notes(root, d) -> list:
    lock = d / "runner.lock"
    if not lock.exists():
        return []
    before, now_ = json.loads(lock.read_text()), runner_manifest(root)
    changed = sorted(k for k in set(before) | set(now_) if before.get(k) != now_.get(k))
    if not changed:
        return []
    return ["test runner config changed since approval: " + ", ".join(changed)
            + " (check that it does not skip or hide the Oracle's tests)"]


def run_gate(root) -> dict:
    rid = active_round(root)
    if rid is None:
        raise SaberError("no active round")
    d = round_dir(root, rid)
    cfg = load_config(root)
    checks = []
    try:
        criteria_hash = check_criteria(root)
        checks.append(_check("criteria", True, "approved and unchanged"))
    except SaberError as e:
        criteria_hash = sha256_file(d / "criteria.md")
        checks.append(_check("criteria", False, str(e)))
    bundle_hash = manifest_hash(bundle_manifest(d / "oracle"))
    locked = _lock_hash(d)
    if locked is None:
        checks.append(_check("bundle", False, "Oracle bundle is not frozen: run /saber:verify"))
    elif locked != bundle_hash:
        checks.append(_check("bundle", False, "Oracle bundle changed after freezing"))
    else:
        checks.append(_check("bundle", True, "frozen and unchanged"))
    wanted = criteria_ids((d / "criteria.md").read_text(), rid)
    checks.append(_builder_coverage(root, rid, wanted))
    if cfg.get("builder_test"):
        ok, detail = _run(cfg["builder_test"], root)
        checks.append(_check("builder_test", ok, detail))
    else:
        checks.append(_check("builder_test", False, "builder_test is not configured: run /saber:init"))
    if checks[1]["ok"]:
        checks.append(_oracle_test(root, cfg, d / "oracle"))
    else:
        checks.append(_check("oracle_test", False, "skipped: bundle not frozen"))
    verdict = {
        "result": "pass" if all(c["ok"] for c in checks) else "fail",
        "checks": checks,
        "notes": _runner_notes(root, d),
        "criteria_hash": criteria_hash,
        "bundle_hash": bundle_hash,
        "fingerprint": workspace_fingerprint(root),
        "at": now(),
    }
    vdir = d / "verdicts"
    write_json(vdir / f"{next_index(vdir)}.json", verdict)
    return verdict


def release_check(root) -> tuple:
    rid = active_round(root)
    if rid is None:
        return True, "no active round"
    d = round_dir(root, rid)
    v = last_verdict(root, rid)
    if v is None:
        return False, "no verdict: run /saber:verify"
    if v.get("result") != "pass":
        return False, "last verdict is fail: fix the code and run /saber:verify"
    try:
        criteria_hash = check_criteria(root)
    except SaberError as e:
        return False, str(e)
    if criteria_hash != v.get("criteria_hash"):
        return False, "criteria differ from the verdict's"
    bundle_hash = manifest_hash(bundle_manifest(d / "oracle"))
    if bundle_hash != _lock_hash(d) or bundle_hash != v.get("bundle_hash"):
        return False, "Oracle bundle changed after the verdict"
    if workspace_fingerprint(root) != v.get("fingerprint"):
        return False, "code changed since the last pass: run /saber:verify again"
    return True, "ok"


def format_verdict(v: dict) -> str:
    lines = [f"SABER verdict: {v['result'].upper()}"]
    for c in v["checks"]:
        first = c["detail"].splitlines()[0] if c["detail"] else ""
        lines.append(f"  {'ok  ' if c['ok'] else 'FAIL'} {c['name']}: {first}")
        if not c["ok"] and c["name"] in ("builder_test", "oracle_test"):
            lines.extend("      " + ln for ln in c["detail"].splitlines()[1:][-30:])
    for n in v.get("notes", []):
        lines.append(f"  NOTE {n}")
    return "\n".join(lines)
