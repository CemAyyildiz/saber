"""PreToolUse guard: Oracle blindness, write protection of .saber/, and the release gate.

A false deny is acceptable, a false allow is not. With no open round every call is allowed.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from .state import SaberError, active_round, load_config, repo_root, round_dir, saber_dir

OWN_CLI = (Path(__file__).resolve().parent.parent / "saber").resolve()  # the bash launcher
ALLOWED_SUBS = ("init", "spec", "check-criteria", "freeze", "gate", "release-check", "status")
# One shape only: [bash] "<path>/scripts/saber" <sub> [plain args]. A quoted path may hold
# Windows backslashes; a double-quoted one never `$` or backtick. Args hold no shell operators.
BASH_ALLOWED = re.compile(
    r'^\s*(?:bash\s+)?'
    r'(?:"(?P<q>[^"$`\n]*[\\/]scripts[\\/]saber)"|\'(?P<s>[^\'\n]*[\\/]scripts[\\/]saber)\''
    r'|(?P<u>[^\s"\';|&$`<>()\\]*/scripts/saber))'
    r'\s+(?P<sub>' + "|".join(re.escape(s) for s in ALLOWED_SUBS) + r')'
    r'(?P<args>\s+[^;|&$`<>()\\\n]*)?\s*$'
)
MENTIONS_SABER = re.compile(r"\.saber\b|saber\.py|scripts[\\/]+saber\b")
GATED = [re.compile(r"\bgit\b.*\b(commit|merge)\b", re.S), re.compile(r"\bgh\s+pr\s+merge\b")]
HUMAN_ONLY = re.compile(r"(saber\.py|scripts[\\/]+saber)[\"']?\s+(approve|close)\b")
TAMPER = re.compile(r"\.claude[\\/](settings[\w.]*\.json|agents\b)|disableAllHooks|\bclaude\s+plugins?\b")
EDIT_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")


def _guards_config(p: Path, root: Path) -> bool:
    """Files that could switch the SABER hook off or replace its Oracle."""
    for base in (root, Path.home()):
        cdir = (base / ".claude").resolve()
        if _inside(p, cdir / "agents") or (p.parent == cdir and p.name.lower().startswith("settings")):
            return True
    return False
# Read/Glob/Grep/Write are path-checked; the rest only report back and touch no files.
ORACLE_TOOLS = ("Read", "Glob", "Grep", "Write", "SubagentHandback", "TodoWrite")


def native(p: str, platform: str = sys.platform) -> str:
    """Git Bash spells C:\\x as /c/x; Windows Python needs the drive form."""
    if platform == "win32":
        m = re.match(r"^/([A-Za-z])(/.*)?$", p)
        if m:
            return m.group(1).upper() + ":" + (m.group(2) or "/")
    return p


def _path(root: Path, cwd: str, p) -> Path:
    q = Path(native(str(p))).expanduser()
    if not q.is_absolute():
        q = Path(native(cwd)) / q
    return q.resolve()


def _inside(p: Path, base: Path) -> bool:
    base = base.resolve()
    return p == base or base in p.parents


def _oracle(event: dict, root: Path, rid: str) -> str | None:
    """The Oracle sees only its round folder: issue, criteria, the contract snapshot taken at
    approval, and its own bundle, plus .saber/config.json for the test command."""
    tool = event.get("tool_name")
    ti = event.get("tool_input") or {}
    cwd = event.get("cwd") or str(root)
    d = round_dir(root, rid).resolve()
    load_config(root)  # a broken config while a round is open fails closed
    if tool not in ORACLE_TOOLS:
        return f"the Oracle may only use {', '.join(ORACLE_TOOLS[:4])}"
    if tool == "Read":
        p = _path(root, cwd, ti.get("file_path", ""))
        ok = p == (saber_dir(root) / "config.json").resolve() or (
            _inside(p, d) and not _inside(p, d / "rejected") and not _inside(p, d / "verdicts"))
        return None if ok else ("the Oracle is blind: it reads only the issue, the criteria and "
                                "the contract snapshot in its round folder")
    if tool in ("Glob", "Grep"):
        for key in ("pattern", "glob"):
            v = str(ti.get(key) or "")
            if (tool == "Glob" or key == "glob") and (".." in v or v.startswith(("/", "~", "\\")) or re.match(r"^[A-Za-z]:", v)):
                return "the Oracle may not search outside its round folder"
        if not ti.get("path"):
            return f"the Oracle must give {tool} a path inside .saber/rounds/{rid}/"
        p = _path(root, cwd, ti["path"])
        return None if _inside(p, d) else "the Oracle may not search outside its round folder"
    if tool == "Write":
        p = _path(root, cwd, ti.get("file_path", ""))
        if not _inside(p, d / "oracle") or p == (d / "oracle").resolve():
            return "the Oracle writes only inside its bundle folder"
        if (d / "oracle.lock").exists():
            return "the Oracle bundle is frozen"
    return None


def _new_text(ti: dict) -> str:
    parts = [str(ti.get("content") or ""), str(ti.get("new_string") or ""),
             str(ti.get("new_source") or "")]
    for e in ti.get("edits") or []:
        if isinstance(e, dict):
            parts.append(str(e.get("new_string") or ""))
    return "\n".join(parts)


def _bash(command: str, root: Path, cwd: str) -> str | None:
    if TAMPER.search(command):
        return "Claude settings, agents and plugins stay unchanged while a SABER round is open"
    if MENTIONS_SABER.search(command):
        m = BASH_ALLOWED.match(command)
        if not m:
            return ("only a single plain call of the plugin's launcher, "
                    'bash "<plugin>/scripts/saber" <command> '
                    f"({', '.join(ALLOWED_SUBS)}) may touch .saber/")
        if _path(root, cwd, m.group("q") or m.group("s") or m.group("u")) != OWN_CLI:
            return "only the SABER plugin's own launcher may touch .saber/"
        return None
    if any(g.search(command) for g in GATED):
        from .gate import release_check
        ok, why = release_check(root)
        if not ok:
            return f"release gate closed: {why}"
    return None


def _builder(event: dict, root: Path, rid: str) -> str | None:
    tool = event.get("tool_name")
    ti = event.get("tool_input") or {}
    cwd = event.get("cwd") or str(root)
    if tool in EDIT_TOOLS:
        target = ti.get("file_path") or ti.get("notebook_path") or ""
        if target and _inside(_path(root, cwd, target), saber_dir(root)):
            return ".saber/ is written only by the SABER plugin's own commands"
        if target and _guards_config(_path(root, cwd, target), root):
            return "Claude settings and agents stay unchanged while a SABER round is open"
        if HUMAN_ONLY.search(_new_text(ti)):
            return "approve and close are the user's steps (/saber:approve, /saber:close)"
        return None
    if tool == "Bash":
        return _bash(str(ti.get("command") or ""), root, cwd)
    if tool in ("Agent", "Task") and str(ti.get("subagent_type") or "").endswith("saber-oracle"):
        if str(ti.get("prompt") or "").strip() != f"SABER round {rid}":
            return f"launch the Oracle with exactly the prompt 'SABER round {rid}' and nothing else"
    return None


def _round_open(cwd: str) -> bool:
    try:
        return (saber_dir(repo_root(cwd)) / "active").exists()
    except SaberError:
        return False


def decide(event: dict) -> str | None:
    cwd = event.get("cwd") or os.getcwd()
    try:
        root = repo_root(cwd)
    except SaberError:
        return None
    if not (saber_dir(root) / "active").exists():
        return None
    try:
        rid = active_round(root)
        if rid is None:
            return None
        if str(event.get("agent_type") or "").endswith("saber-oracle"):
            return _oracle(event, root, rid)
        return _builder(event, root, rid)
    except Exception as e:  # fail closed while a round is open
        return f"hook error while a round is open, refusing ({type(e).__name__}: {e})"


def main_hook(stdin_text: str) -> str:
    try:
        event = json.loads(stdin_text)
        if not isinstance(event, dict):
            raise ValueError("hook input is not an object")
    except ValueError:
        reason = "unreadable hook input while a round is open" if _round_open(os.getcwd()) else None
    else:
        reason = decide(event)
    if not reason:
        return ""
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": f"SABER: {reason}",
    }})
