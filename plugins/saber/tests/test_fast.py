from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import make_repo, run_cli, write
from saberlib.fast import round_may_be_open


class FastPathTests(unittest.TestCase):
    def test_no_saber_dir(self):
        self.assertFalse(round_may_be_open(str(make_repo())))

    def test_active_round_found_from_subdir(self):
        root = make_repo()
        write(root, ".saber/active", "gh-1\n")
        (root / "src/deep").mkdir(parents=True)
        self.assertTrue(round_may_be_open(str(root / "src/deep")))

    def test_stops_at_nested_repo(self):
        outer = make_repo()
        write(outer, ".saber/active", "gh-1\n")
        inner = outer / "vendor/lib"
        inner.mkdir(parents=True)
        (inner / ".git").write_text("gitdir: elsewhere\n")
        self.assertFalse(round_may_be_open(str(inner)))

    def test_outside_any_repo(self):
        self.assertFalse(round_may_be_open(tempfile.mkdtemp()))

    def test_missing_cwd_is_treated_as_maybe(self):
        self.assertTrue(round_may_be_open(""))

    def test_cli_hook_fast_path_prints_nothing(self):
        root = make_repo()
        ev = {"cwd": str(root), "tool_name": "Bash", "tool_input": {"command": "git commit -m x"}}
        r = run_cli(root, "hook", stdin=json.dumps(ev))
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_cli_hook_still_denies_in_open_round(self):
        root = make_repo()
        write(root, ".saber/active", "gh-1\n")
        write(root, ".saber/rounds/gh-1/criteria.md", "- **C1** [#gh-1/C1] x\n")
        ev = {"cwd": str(Path(root)), "tool_name": "Bash", "tool_input": {"command": "git commit -m x"}}
        r = run_cli(root, "hook", stdin=json.dumps(ev))
        self.assertIn('"deny"', r.stdout)


if __name__ == "__main__":
    unittest.main()
