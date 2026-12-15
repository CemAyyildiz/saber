#!/usr/bin/env python3
"""SABER command line: the only writer of .saber/ state, and the hook entry point."""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

def hook_fast_path() -> int:
    """`saber.py hook` before argparse and the heavy imports: no round, no work."""
    import json
    from saberlib.fast import round_may_be_open
    text = sys.stdin.read()
    try:
        cwd = json.loads(text).get("cwd") or os.getcwd()
    except (ValueError, AttributeError):
        cwd = os.getcwd()
    if not round_may_be_open(cwd):
        return 0
    from saberlib.hook import main_hook
    out = main_hook(text)
    if out:
        print(out)
    return 0


if sys.argv[1:] == ["hook"]:
    sys.exit(hook_fast_path())

from saberlib import rounds  # noqa: E402
from saberlib.state import SaberError, repo_root  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="saber.py")
    sub = p.add_subparsers(dest="cmd", required=True)

    i = sub.add_parser("init")
    i.add_argument("--contract", action="append", default=[])
    i.add_argument("--builder-test")
    i.add_argument("--oracle-test")
    i.add_argument("--service-start")
    i.add_argument("--service-url")
    i.add_argument("--force", action="store_true")

    s = sub.add_parser("spec")
    s.add_argument("--id", required=True)
    s.add_argument("--issue-file", required=True)
    s.add_argument("--criteria-file", required=True)

    for name in ("approve", "check-criteria", "freeze", "gate", "release-check", "status", "hook"):
        sub.add_parser(name)

    c = sub.add_parser("close")
    c.add_argument("mode", choices=["done", "abandon"])
    c.add_argument("reason", nargs="*")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.cmd == "hook":
        from saberlib.hook import main_hook
        out = main_hook(sys.stdin.read())
        if out:
            print(out)
        return 0
    try:
        root = repo_root(os.getcwd())
        return run(args, root)
    except SaberError as e:
        print(f"saber: {e}", file=sys.stderr)
        return 1


def run(args, root) -> int:
    if args.cmd == "init":
        cfg = {"contract": args.contract, "builder_test": args.builder_test,
               "oracle_test": args.oracle_test}
        if args.service_start or args.service_url:
            if not (args.service_start and args.service_url):
                raise SaberError("--service-start and --service-url go together")
            cfg["service"] = {"start": args.service_start, "url": args.service_url}
        print(f"wrote {rounds.init(root, cfg, force=args.force).relative_to(root)}")
    elif args.cmd == "spec":
        d = rounds.spec(root, args.id, args.issue_file, args.criteria_file)
        print(f"round {args.id} opened at {d.relative_to(root)}; the user approves with /saber:approve")
    elif args.cmd == "approve":
        print(f"criteria approved and frozen (sha256 {rounds.approve(root)[:12]})")
    elif args.cmd == "check-criteria":
        print(f"criteria unchanged (sha256 {rounds.check_criteria(root)[:12]})")
    elif args.cmd == "freeze":
        from saberlib.freeze import freeze
        r = freeze(root)
        print(f"oracle bundle frozen ({len(r['files'])} files, sha256 {r['hash'][:12]})")
    elif args.cmd == "gate":
        from saberlib.gate import format_verdict, run_gate
        v = run_gate(root)
        print(format_verdict(v))
        return 0 if v["result"] == "pass" else 1
    elif args.cmd == "release-check":
        from saberlib.gate import release_check
        ok, why = release_check(root)
        print("release: open" if ok else f"release: closed ({why})")
        return 0 if ok else 1
    elif args.cmd == "status":
        print(rounds.status(root))
    elif args.cmd == "close":
        p = rounds.close(root, args.mode, " ".join(args.reason))
        print(f"round closed ({args.mode}); record at {p.relative_to(root)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
