from __future__ import annotations

import json
import unittest

from tests.helpers import make_repo, run_cli, write
from saberlib import rounds, state

CRITERIA = (
    "# Criteria\n\n"
    "- **C1** [#gh-1/C1] Given a returning customer When they order Then 10% off\n"
    "- **C2** [#gh-1/C2] Given a new customer When they order Then no discount\n"
)


def drafts(root, criteria=CRITERIA):
    return (
        write(root, "SABER_ISSUE.md", "Loyalty discount\n"),
        write(root, "SABER_CRITERIA.md", criteria),
    )


class RoundTests(unittest.TestCase):
    def test_init_writes_config_and_refuses_overwrite(self):
        root = make_repo()
        rounds.init(root, {"builder_test": "true"})
        cfg = json.loads((root / ".saber/config.json").read_text())
        self.assertEqual(cfg["builder_test"], "true")
        with self.assertRaises(state.SaberError):
            rounds.init(root, {"builder_test": "false"})
        rounds.init(root, {"builder_test": "false"}, force=True)
        self.assertEqual(state.load_config(root)["builder_test"], "false")

    def test_init_refuses_while_a_round_is_open(self):
        # Otherwise the Builder could swap oracle_test for `true` and pass the gate.
        root = make_repo()
        rounds.init(root, {"oracle_test": "pytest {bundle}"})
        rounds.spec(root, "gh-1", *drafts(root))
        with self.assertRaisesRegex(state.SaberError, "round gh-1 is open"):
            rounds.init(root, {"oracle_test": "true"}, force=True)
        self.assertEqual(state.load_config(root)["oracle_test"], "pytest {bundle}")

    def test_spec_creates_round_and_active(self):
        root = make_repo()
        issue, crit = drafts(root)
        d = rounds.spec(root, "gh-1", issue, crit)
        self.assertEqual(state.active_round(root), "gh-1")
        self.assertEqual((d / "criteria.md").read_text(), CRITERIA)
        self.assertTrue((d / "issue.md").exists())
        self.assertFalse(issue.exists())
        self.assertFalse(crit.exists())

    def test_spec_refuses_second_round(self):
        root = make_repo()
        rounds.spec(root, "gh-1", *drafts(root))
        issue, crit = drafts(root, CRITERIA.replace("gh-1", "gh-2"))
        with self.assertRaisesRegex(state.SaberError, "already open"):
            rounds.spec(root, "gh-2", issue, crit)

    def test_spec_refuses_untagged_criteria(self):
        root = make_repo()
        issue, crit = drafts(root, "- C1 no tag here\n")
        with self.assertRaisesRegex(state.SaberError, "tag"):
            rounds.spec(root, "gh-1", issue, crit)
        self.assertIsNone(state.active_round(root))

    def test_spec_refuses_bad_id(self):
        root = make_repo()
        with self.assertRaises(state.SaberError):
            rounds.spec(root, "../x", *drafts(root))

    def test_spec_can_redo_before_approve(self):
        root = make_repo()
        rounds.spec(root, "gh-1", *drafts(root))
        new = CRITERIA + "- **C3** [#gh-1/C3] Given x When y Then z\n"
        d = rounds.spec(root, "gh-1", *drafts(root, new))
        self.assertIn("C3", (d / "criteria.md").read_text())

    def test_spec_refuses_redo_after_approve(self):
        root = make_repo()
        rounds.spec(root, "gh-1", *drafts(root))
        rounds.approve(root)
        with self.assertRaisesRegex(state.SaberError, "approved"):
            rounds.spec(root, "gh-1", *drafts(root))

    def test_approve_locks_and_refuses_twice(self):
        root = make_repo()
        rounds.spec(root, "gh-1", *drafts(root))
        h = rounds.approve(root)
        lock = root / ".saber/rounds/gh-1/criteria.lock"
        self.assertEqual(lock.read_text().strip(), h)
        with self.assertRaises(state.SaberError):
            rounds.approve(root)

    def test_approve_snapshots_contract(self):
        root = make_repo()
        write(root, "openapi.yaml", "openapi: 3.0.0\n")
        write(root, "docs/api.md", "api\n")
        write(root, "src/impl.py", "secret = 1\n")
        rounds.init(root, {"contract": ["openapi.yaml", "docs/*", "missing.md"]})
        d = rounds.spec(root, "gh-1", *drafts(root))
        rounds.approve(root)
        self.assertEqual((d / "contract/openapi.yaml").read_text(), "openapi: 3.0.0\n")
        self.assertTrue((d / "contract/docs/api.md").exists())
        self.assertFalse((d / "contract/src").exists())
        write(root, "openapi.yaml", "changed by the Builder\n")
        self.assertEqual((d / "contract/openapi.yaml").read_text(), "openapi: 3.0.0\n")

    def test_approve_without_round(self):
        with self.assertRaises(state.SaberError):
            rounds.approve(make_repo())

    def test_check_criteria_detects_tamper(self):
        root = make_repo()
        d = rounds.spec(root, "gh-1", *drafts(root))
        with self.assertRaisesRegex(state.SaberError, "not approved"):
            rounds.check_criteria(root)
        rounds.approve(root)
        rounds.check_criteria(root)
        (d / "criteria.md").write_text(CRITERIA + "extra\n")
        with self.assertRaisesRegex(state.SaberError, "changed"):
            rounds.check_criteria(root)

    def test_close_abandon_clears_active(self):
        root = make_repo()
        d = rounds.spec(root, "gh-1", *drafts(root))
        rounds.close(root, "abandon", "wrong idea")
        self.assertIsNone(state.active_round(root))
        closed = json.loads((d / "closed.json").read_text())
        self.assertEqual(closed["mode"], "abandon")
        self.assertEqual(closed["reason"], "wrong idea")

    def test_close_bad_mode(self):
        root = make_repo()
        rounds.spec(root, "gh-1", *drafts(root))
        with self.assertRaises(state.SaberError):
            rounds.close(root, "maybe", "")

    def test_status_text(self):
        root = make_repo()
        self.assertIn("no active round", rounds.status(root))
        rounds.spec(root, "gh-1", *drafts(root))
        text = rounds.status(root)
        self.assertIn("gh-1", text)
        self.assertIn("C1, C2", text)
        self.assertIn("criteria: not approved", text)


class CliTests(unittest.TestCase):
    def test_cli_error_exit_code(self):
        root = make_repo()
        r = run_cli(root, "approve")
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stderr.startswith("saber:"), r.stderr)

    def test_cli_spec_and_status(self):
        root = make_repo()
        drafts(root)
        r = run_cli(root, "spec", "--id", "gh-1", "--issue-file", "SABER_ISSUE.md",
                    "--criteria-file", "SABER_CRITERIA.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run_cli(root, "status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("gh-1", r.stdout)

    def test_cli_init(self):
        root = make_repo()
        r = run_cli(root, "init", "--contract", "openapi.yaml", "--contract", "docs/*",
                    "--builder-test", "pytest", "--oracle-test", "pytest {bundle}",
                    "--service-start", "python app.py", "--service-url", "http://127.0.0.1:8000")
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = state.load_config(root)
        self.assertEqual(cfg["contract"], ["openapi.yaml", "docs/*"])
        self.assertEqual(cfg["service"], {"start": "python app.py", "url": "http://127.0.0.1:8000"})


if __name__ == "__main__":
    unittest.main()
