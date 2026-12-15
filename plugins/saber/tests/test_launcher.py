"""The bash launcher `scripts/saber`: finds a real Python, or fails closed in an open round."""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import SCRIPTS, make_repo, write

LAUNCHER = SCRIPTS / "saber"
BASH = shutil.which("bash")


def bin_dir(**links: str) -> Path:
    """A PATH folder holding only the named programs (name -> target or shell body)."""
    d = Path(tempfile.mkdtemp(prefix="saber-bin-"))
    for name, target in links.items():
        p = d / name
        if target.startswith("#!"):
            p.write_text(target)
            p.chmod(p.stat().st_mode | stat.S_IEXEC)
        else:
            p.symlink_to(target)
    return d


GIT = os.path.realpath(shutil.which("git") or "git")


def launch(cwd: Path, path: Path, *args: str, stdin: str = "") -> subprocess.CompletedProcess:
    (path / "git").symlink_to(GIT)
    env = {"PATH": str(path), "HOME": os.environ.get("HOME", "")}
    return subprocess.run([BASH, str(LAUNCHER), *args], cwd=cwd, env=env, input=stdin,
                          capture_output=True, text=True)


@unittest.skipIf(BASH is None or sys.platform == "win32", "needs bash and symlinks")
class LauncherTests(unittest.TestCase):
    def test_runs_with_python3(self):
        root = make_repo()
        r = launch(root, bin_dir(python3=sys.executable), "status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no active round", r.stdout)

    def test_falls_back_to_python(self):
        root = make_repo()
        r = launch(root, bin_dir(python=sys.executable), "status")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_skips_a_broken_python3(self):
        root = make_repo()
        broken = "#!/bin/sh\necho 'Python was not found' >&2\nexit 9009\n"
        r = launch(root, bin_dir(python3=broken, python=sys.executable), "status")
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_skips_store_alias(self):
        root = make_repo()
        store = Path(tempfile.mkdtemp()) / "Microsoft" / "WindowsApps"
        store.mkdir(parents=True)
        fake = store / "python3"
        fake.write_text("#!/bin/sh\ntouch \"$HOME/store-opened\"\nexit 0\n")
        fake.chmod(0o755)
        home = Path(tempfile.mkdtemp())
        env = {"PATH": f"{store}{os.pathsep}{bin_dir(python=sys.executable, git=GIT)}",
               "HOME": str(home)}
        r = subprocess.run([BASH, str(LAUNCHER), "status"], cwd=root, env=env,
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((home / "store-opened").exists())

    def test_no_python_command_fails_with_help(self):
        root = make_repo()
        r = launch(root, bin_dir(), "status")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Python 3.9", r.stderr)

    def test_no_python_hook_allows_without_round(self):
        root = make_repo()
        r = launch(root, bin_dir(), "hook", stdin=json.dumps({"cwd": str(root)}))
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_no_python_hook_denies_in_open_round(self):
        root = make_repo()
        write(root, ".saber/active", "gh-1\n")
        (root / "src").mkdir()
        r = launch(root / "src", bin_dir(), "hook", stdin=json.dumps({"cwd": str(root / "src")}))
        self.assertEqual(r.returncode, 0)
        out = json.loads(r.stdout)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("Python", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_passes_arguments_through(self):
        root = make_repo()
        r = launch(root, bin_dir(python3=sys.executable), "init", "--builder-test", "npm test",
                   "--oracle-test", "node --test {bundle}")
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = json.loads((root / ".saber/config.json").read_text())
        self.assertEqual(cfg["builder_test"], "npm test")


if __name__ == "__main__":
    unittest.main()
