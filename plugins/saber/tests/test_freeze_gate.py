from __future__ import annotations

import json
import shlex
import socket
import sys
import unittest

from tests.helpers import make_repo, write, symlink_or_skip
from saberlib import rounds, state
from saberlib.freeze import freeze
from saberlib.gate import release_check, run_gate

PY = shlex.quote(sys.executable)
CRITERIA = "- **C1** [#gh-1/C1] add works\n- **C2** [#gh-1/C2] add is commutative\n"
BUILDER_TEST = (
    "import unittest\nimport calc\n\n"
    "class T(unittest.TestCase):\n"
    "    def test_add(self):  # [#gh-1/C1]\n        self.assertEqual(calc.add(2, 3), 5)\n\n"
    "    def test_comm(self):  # [#gh-1/C2]\n        self.assertEqual(calc.add(1, 4), calc.add(4, 1))\n"
)
ORACLE_TEST = (
    "import unittest\nimport calc\n\n"
    "class O(unittest.TestCase):\n"
    "    def test_c1(self):  # #gh-1/C1\n        self.assertEqual(calc.add(10, 5), 15)\n\n"
    "    def test_c2(self):  # #gh-1/C2\n        self.assertEqual(calc.add(7, 2), calc.add(2, 7))\n"
)


SERVICE_TEST = (
    "import os, unittest, urllib.request\n\n"
    "class S(unittest.TestCase):\n"
    "    def test_up(self):  # #gh-1/C1 #gh-1/C2\n"
    "        with urllib.request.urlopen(os.environ['SABER_URL']) as r:\n"
    "            self.assertEqual(r.status, 200)\n"
)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_port(port):
    import time
    for _ in range(100):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.05)
    raise RuntimeError("port never opened")


def project(config_extra=None, files=None):
    root = make_repo()
    for rel, text in (files or {}).items():
        write(root, rel, text)
    write(root, "calc.py", "def add(a, b):\n    return a + b\n")
    write(root, "app_tests/test_calc.py", BUILDER_TEST)
    cfg = {
        "builder_test": f"{PY} -m unittest discover -s app_tests",
        "oracle_test": f"{PY} -m unittest discover -s {{bundle}} -p 'test_*.py'",
    }
    cfg.update(config_extra or {})
    rounds.init(root, cfg)
    write(root, "SABER_ISSUE.md", "add\n")
    write(root, "SABER_CRITERIA.md", CRITERIA)
    rounds.spec(root, "gh-1", root / "SABER_ISSUE.md", root / "SABER_CRITERIA.md")
    rounds.approve(root)
    return root


def bundle(root, name="test_oracle.py", text=ORACLE_TEST):
    return write(root, f".saber/rounds/gh-1/oracle/{name}", text)


class FreezeTests(unittest.TestCase):
    def test_freeze_halts_on_empty(self):
        root = project()
        with self.assertRaisesRegex(state.SaberError, "halt:empty"):
            freeze(root)

    def test_freeze_halts_on_unapproved_criteria(self):
        root = project()
        (root / ".saber/rounds/gh-1/criteria.md").write_text(CRITERIA + "x\n")
        bundle(root)
        with self.assertRaisesRegex(state.SaberError, "halt:criteria"):
            freeze(root)

    def test_freeze_halts_on_denylist_and_moves_to_rejected(self):
        root = project()
        bundle(root)
        bundle(root, "conftest.py", "import calc\n")
        with self.assertRaisesRegex(state.SaberError, "halt:denylist:conftest.py"):
            freeze(root)
        d = root / ".saber/rounds/gh-1"
        self.assertTrue((d / "rejected/1/conftest.py").exists())
        self.assertEqual(list((d / "oracle").iterdir()), [])

    def test_freeze_halts_on_symlink(self):
        root = project()
        bundle(root)
        symlink_or_skip(self, root / ".saber/rounds/gh-1/oracle/link.py", root / "calc.py")
        with self.assertRaisesRegex(state.SaberError, "halt:symlink"):
            freeze(root)

    def test_freeze_halts_on_uncovered_criterion(self):
        root = project()
        bundle(root, text=ORACLE_TEST.replace("#gh-1/C2", "nothing"))
        with self.assertRaisesRegex(state.SaberError, "halt:uncovered:C2"):
            freeze(root)

    def test_freeze_success_then_already_frozen(self):
        root = project()
        bundle(root)
        r = freeze(root)
        self.assertEqual(r["status"], "frozen")
        lock = json.loads((root / ".saber/rounds/gh-1/oracle.lock").read_text())
        self.assertEqual(lock["hash"], r["hash"])
        with self.assertRaisesRegex(state.SaberError, "halt:already-frozen"):
            freeze(root)


class PlatformTests(unittest.TestCase):
    def test_commands_run_in_git_bash_on_windows(self):
        from saberlib.gate import shell_argv
        env = {"SABER_SHELL": r"C:\Program Files\Git\usr\bin\bash.exe"}
        self.assertEqual(shell_argv("pytest -q 'a b'", "win32", env),
                         ([r"C:\Program Files\Git\usr\bin\bash.exe", "-c", "pytest -q 'a b'"], False))
        self.assertEqual(shell_argv("pytest", "win32", {}, find=lambda: None), ("pytest", True))
        self.assertEqual(shell_argv("pytest", "linux", env), ("pytest", True))

    def test_gate_finds_git_bash_without_the_launcher(self):
        from saberlib.gate import find_git_bash, shell_argv
        files = {"C:/Program Files/Git/bin/bash.exe", "C:/Program Files/Git/usr/bin/bash.exe"}
        which = {"git": "C:/Program Files/Git/cmd/git.exe"}.get
        self.assertEqual(find_git_bash(which, files.__contains__), "C:/Program Files/Git/bin/bash.exe")
        which = {"git": "C:/Program Files/Git/mingw64/bin/git.exe"}.get
        self.assertEqual(find_git_bash(which, files.__contains__), "C:/Program Files/Git/bin/bash.exe")
        self.assertIsNone(find_git_bash({}.get, files.__contains__))
        # never WSL's bash from System32
        which = {"git": "C:/Windows/System32/git.exe"}.get
        self.assertIsNone(find_git_bash(which, {"C:/Windows/System32/bash.exe"}.__contains__))
        found = shell_argv("pytest", "win32", {}, find=lambda: "C:/Git/bin/bash.exe")
        self.assertEqual(found, (["C:/Git/bin/bash.exe", "-c", "pytest"], False))

    def test_bundle_path_uses_forward_slashes_on_windows(self):
        from pathlib import PureWindowsPath, PurePosixPath
        from saberlib.gate import bundle_arg
        self.assertEqual(bundle_arg(PureWindowsPath(r"C:\p\.saber\rounds\x\oracle"), "win32"),
                         "C:/p/.saber/rounds/x/oracle")
        self.assertEqual(bundle_arg(PurePosixPath("/p/.saber/oracle"), "linux"), "/p/.saber/oracle")

    def test_service_process_handling_per_platform(self):
        from saberlib.gate import kill_argv, spawn_kwargs
        self.assertEqual(spawn_kwargs("linux"), {"start_new_session": True})
        self.assertIn("creationflags", spawn_kwargs("win32"))
        self.assertEqual(kill_argv(1234), ["taskkill", "/PID", "1234", "/T", "/F"])


class GateTests(unittest.TestCase):
    def frozen(self, **cfg):
        root = project(cfg)
        bundle(root)
        freeze(root)
        return root

    def test_gate_pass(self):
        root = self.frozen()
        v = run_gate(root)
        self.assertEqual(v["result"], "pass", v)
        self.assertTrue((root / ".saber/rounds/gh-1/verdicts/1.json").exists())
        self.assertEqual(release_check(root), (True, "ok"))

    def test_gate_fail_when_oracle_test_fails(self):
        root = self.frozen()
        write(root, "calc.py", "def add(a, b):\n    return 5\n")
        v = run_gate(root)
        self.assertEqual(v["result"], "fail")
        failed = [c["name"] for c in v["checks"] if not c["ok"]]
        self.assertIn("oracle_test", failed)
        ok, why = release_check(root)
        self.assertFalse(ok)
        self.assertIn("fail", why)

    def test_gate_fail_when_builder_untagged(self):
        root = self.frozen()
        write(root, "app_tests/test_calc.py", BUILDER_TEST.replace("[#gh-1/C2]", ""))
        v = run_gate(root)
        check = {c["name"]: c for c in v["checks"]}["builder_coverage"]
        self.assertFalse(check["ok"])
        self.assertIn("C2", check["detail"])

    def test_gate_fail_when_not_frozen(self):
        root = project()
        bundle(root)
        v = run_gate(root)
        self.assertEqual(v["result"], "fail")
        self.assertFalse({c["name"]: c for c in v["checks"]}["bundle"]["ok"])

    def test_gate_fail_when_builder_test_not_configured(self):
        root = self.frozen(builder_test=None)
        v = run_gate(root)
        self.assertEqual(v["result"], "fail")

    def test_release_check_no_verdict(self):
        root = self.frozen()
        ok, why = release_check(root)
        self.assertFalse(ok)
        self.assertIn("no verdict", why)

    def test_release_check_stale_after_edit(self):
        root = self.frozen()
        run_gate(root)
        write(root, "calc.py", "def add(a, b):\n    return b + a\n")
        ok, why = release_check(root)
        self.assertFalse(ok)
        self.assertIn("code changed", why)

    def test_release_check_stale_after_new_untracked_file(self):
        root = self.frozen()
        run_gate(root)
        write(root, "notes.txt", "hi\n")
        self.assertFalse(release_check(root)[0])

    def test_release_check_bundle_tamper(self):
        root = self.frozen()
        run_gate(root)
        bundle(root, text=ORACLE_TEST + "\n# edited\n")
        ok, why = release_check(root)
        self.assertFalse(ok)
        self.assertIn("bundle", why)

    def test_release_check_criteria_tamper(self):
        root = self.frozen()
        run_gate(root)
        (root / ".saber/rounds/gh-1/criteria.md").write_text(CRITERIA + "x\n")
        self.assertFalse(release_check(root)[0])

    def test_verdict_notes_test_runner_config_changed_since_approval(self):
        root = self.frozen()
        self.assertEqual(run_gate(root)["notes"], [])
        write(root, "conftest.py", "collect_ignore_glob = ['*']\n")
        write(root, "pyproject.toml", "[tool.pytest.ini_options]\n")
        v = run_gate(root)
        self.assertEqual(len(v["notes"]), 1)
        self.assertIn("conftest.py", v["notes"][0])
        self.assertIn("pyproject.toml", v["notes"][0])
        from saberlib.gate import format_verdict
        self.assertIn("NOTE", format_verdict(v))

    def test_release_survives_commit_of_verified_code(self):
        from tests.helpers import git
        root = self.frozen()
        run_gate(root)
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "feat: add")
        self.assertEqual(release_check(root), (True, "ok"))
        rounds.close(root, "done", "merged")
        self.assertIsNone(state.active_round(root))

    def test_close_done_requires_release(self):
        root = self.frozen()
        with self.assertRaises(state.SaberError):
            rounds.close(root, "done", "")
        run_gate(root)
        rounds.close(root, "done", "shipped")
        self.assertIsNone(state.active_round(root))

    def test_gate_refuses_when_url_is_already_served(self):
        import subprocess
        port = free_port()
        other = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            wait_port(port)
            root = project({"service": {"start": f"{PY} -m http.server {port} --bind 127.0.0.1",
                                        "url": f"http://127.0.0.1:{port}/"}})
            bundle(root, text=SERVICE_TEST)
            freeze(root)
            v = run_gate(root)
            check = {c["name"]: c for c in v["checks"]}["oracle_test"]
            self.assertFalse(check["ok"])
            self.assertIn("already answers", check["detail"])
        finally:
            other.kill()
            other.wait()

    def test_service_gets_port_from_url(self):
        port = free_port()
        root = project({"service": {
            "start": f"{PY} -c \"import os, http.server as h; "
                     f"h.HTTPServer(('127.0.0.1', int(os.environ['PORT'])), h.SimpleHTTPRequestHandler).serve_forever()\"",
            "url": f"http://127.0.0.1:{port}/"}})
        bundle(root, text=SERVICE_TEST)
        freeze(root)
        self.assertEqual(run_gate(root)["result"], "pass")

    def test_gate_with_service(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        url = f"http://127.0.0.1:{port}/"
        root = project({"service": {"start": f"{PY} -m http.server {port} --bind 127.0.0.1",
                                    "url": url}})
        bundle(root, text=(
            "import os, unittest, urllib.request\n\n"
            "class S(unittest.TestCase):\n"
            "    def test_up(self):  # #gh-1/C1 #gh-1/C2\n"
            "        with urllib.request.urlopen(os.environ['SABER_URL']) as r:\n"
            "            self.assertEqual(r.status, 200)\n"
        ))
        freeze(root)
        v = run_gate(root)
        self.assertEqual(v["result"], "pass", json.dumps(v, indent=1))
        with socket.socket() as s:
            self.assertNotEqual(s.connect_ex(("127.0.0.1", port)), 0, "service left running")


if __name__ == "__main__":
    unittest.main()
