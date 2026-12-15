from __future__ import annotations

import unittest

from tests.helpers import git, make_repo, write  # noqa: F401  (sets sys.path)
from saberlib import state
from saberlib.fingerprint import workspace_fingerprint


class StateTests(unittest.TestCase):
    def test_criteria_ids_parses_tags(self):
        text = "- **C1** [#gh-1/C1] a\n- **C2** [#gh-1/C2] b\n[#other/C9]\n[#gh-1/C2] again"
        self.assertEqual(state.criteria_ids(text, "gh-1"), [1, 2])

    def test_criteria_ids_does_not_match_longer_id(self):
        self.assertEqual(state.criteria_ids("[#gh-12/C1]", "gh-1"), [])

    def test_round_id_validation(self):
        self.assertTrue(state.valid_round_id("gh-12"))
        self.assertTrue(state.valid_round_id("loyalty-discount"))
        for bad in ("../x", "A", "", "-x", "a" * 41, "a/b"):
            self.assertFalse(state.valid_round_id(bad), bad)

    def test_manifest_hash_changes_with_content(self):
        root = make_repo()
        d = root / "bundle"
        write(root, "bundle/test_a.py", "a")
        h1 = state.manifest_hash(state.bundle_manifest(d))
        write(root, "bundle/test_a.py", "b")
        h2 = state.manifest_hash(state.bundle_manifest(d))
        self.assertNotEqual(h1, h2)
        self.assertEqual(list(state.bundle_manifest(d)), ["test_a.py"])

    def test_next_index(self):
        root = make_repo()
        d = root / "v"
        self.assertEqual(state.next_index(d), 1)
        write(root, "v/1.json", "{}")
        write(root, "v/3.json", "{}")
        self.assertEqual(state.next_index(d), 4)

    def test_load_config_defaults(self):
        root = make_repo()
        cfg = state.load_config(root)
        self.assertEqual(cfg["contract"], [])
        self.assertIsNone(cfg["builder_test"])
        self.assertIn("conftest.py", cfg["bundle_denylist"])

    def test_active_round(self):
        root = make_repo()
        self.assertIsNone(state.active_round(root))
        write(root, ".saber/active", "gh-3\n")
        self.assertEqual(state.active_round(root), "gh-3")

    def test_repo_root_outside_git(self):
        import tempfile
        with self.assertRaises(state.SaberError):
            state.repo_root(tempfile.mkdtemp())


class FingerprintTests(unittest.TestCase):
    def test_fingerprint_stable_and_ignores_saber(self):
        root = make_repo()
        a = workspace_fingerprint(root)
        self.assertEqual(a, workspace_fingerprint(root))
        write(root, ".saber/rounds/x/verdicts/1.json", "{}")
        self.assertEqual(a, workspace_fingerprint(root))

    def test_fingerprint_changes_on_untracked_file(self):
        root = make_repo()
        a = workspace_fingerprint(root)
        write(root, "src/new.py", "x = 1\n")
        self.assertNotEqual(a, workspace_fingerprint(root))

    def test_fingerprint_changes_on_untracked_content(self):
        root = make_repo()
        write(root, "src/new.py", "x = 1\n")
        a = workspace_fingerprint(root)
        write(root, "src/new.py", "x = 2\n")
        self.assertNotEqual(a, workspace_fingerprint(root))

    def test_fingerprint_changes_on_edit(self):
        root = make_repo()
        a = workspace_fingerprint(root)
        write(root, "README.md", "changed\n")
        self.assertNotEqual(a, workspace_fingerprint(root))

    def test_fingerprint_is_about_content_not_commits(self):
        root = make_repo()
        write(root, "src/new.py", "x = 1\n")
        a = workspace_fingerprint(root)
        git(root, "add", "-A")
        git(root, "commit", "-q", "-m", "c")
        self.assertEqual(a, workspace_fingerprint(root))
        self.assertEqual(git(root, "status", "--porcelain"), "")  # the real index is untouched

    def test_fingerprint_ignores_gitignored_files(self):
        root = make_repo()
        write(root, ".gitignore", "build/\n")
        a = workspace_fingerprint(root)
        write(root, "build/out.bin", "x")
        self.assertEqual(a, workspace_fingerprint(root))

    def test_fingerprint_without_head(self):
        root = make_repo(commit=False)
        a = workspace_fingerprint(root)
        self.assertIsInstance(a, str)
        write(root, "a.txt", "1")
        self.assertNotEqual(a, workspace_fingerprint(root))


if __name__ == "__main__":
    unittest.main()
