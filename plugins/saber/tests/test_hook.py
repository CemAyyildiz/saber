from __future__ import annotations

import json
import shlex
import tempfile
import unittest

from tests.helpers import SABER_PY, SCRIPTS, make_repo, symlink_or_skip, write
from tests.test_freeze_gate import bundle, project
from saberlib import rounds
from saberlib.freeze import freeze
from saberlib.gate import run_gate
from saberlib.hook import decide, main_hook

ORACLE = "saber:saber-oracle"
LAUNCHER = SCRIPTS / "saber"
CLI = f'bash "{LAUNCHER}"'


def ev(root, tool, agent=None, **tool_input):
    e = {"cwd": str(root), "tool_name": tool, "tool_input": tool_input,
         "hook_event_name": "PreToolUse"}
    if agent:
        e["agent_type"] = agent
        e["agent_id"] = "a1"
    return e


def rd(root, rel=""):
    return str(root / ".saber/rounds/gh-1" / rel)


class NoRoundTests(unittest.TestCase):
    def test_no_round_allows_everything(self):
        root = make_repo()
        self.assertIsNone(decide(ev(root, "Bash", command="git commit -m x")))
        self.assertIsNone(decide(ev(root, "Write", file_path=str(root / ".saber/x"), content="")))
        self.assertIsNone(decide(ev(root, "Read", ORACLE, file_path=str(root / "calc.py"))))

    def test_hook_outside_git_allows(self):
        self.assertIsNone(decide(ev(tempfile.mkdtemp(), "Bash", command="git commit")))


class OracleTests(unittest.TestCase):
    def setUp(self):
        self.root = project({"contract": ["docs/*", "openapi.yaml"]},
                            files={"docs/api.md": "add(a, b)\n", "openapi.yaml": "openapi: 3.0.0\n"})

    def read(self, path):
        return decide(ev(self.root, "Read", ORACLE, file_path=str(path)))

    def test_oracle_reads_contract_snapshot_ok(self):
        self.assertIsNone(self.read(rd(self.root, "contract/docs/api.md")))
        self.assertIsNone(self.read(rd(self.root, "contract/openapi.yaml")))

    def test_oracle_reads_live_contract_denied(self):
        # The Builder can edit the live files; the Oracle sees only what the user approved.
        self.assertIsNotNone(self.read(self.root / "docs/api.md"))

    def test_oracle_may_hand_back(self):
        self.assertIsNone(decide(ev(self.root, "SubagentHandback", ORACLE, message="done")))
        self.assertIsNone(decide(ev(self.root, "TodoWrite", ORACLE, todos=[])))

    def test_oracle_reads_criteria_ok(self):
        self.assertIsNone(self.read(rd(self.root, "criteria.md")))
        self.assertIsNone(self.read(rd(self.root, "issue.md")))
        self.assertIsNone(self.read(self.root / ".saber/config.json"))

    def test_oracle_reads_source_denied(self):
        self.assertIsNotNone(self.read(self.root / "calc.py"))
        self.assertIsNotNone(self.read(self.root / "app_tests/test_calc.py"))

    def test_oracle_relative_dotdot_denied(self):
        self.assertIsNotNone(self.read(rd(self.root, "oracle/../../../../calc.py")))

    def test_oracle_symlink_escape_denied(self):
        link = self.root / ".saber/rounds/gh-1/oracle/peek.py"
        symlink_or_skip(self, link, self.root / "calc.py")
        self.assertIsNotNone(self.read(link))

    def test_oracle_grep_without_path_denied(self):
        self.assertIsNotNone(decide(ev(self.root, "Grep", ORACLE, pattern="def ")))
        self.assertIsNotNone(decide(ev(self.root, "Grep", ORACLE, pattern="def ",
                                       path=str(self.root))))
        self.assertIsNotNone(decide(ev(self.root, "Grep", ORACLE, pattern="def ",
                                       path=str(self.root / "calc.py"))))

    def test_oracle_search_in_round_ok(self):
        self.assertIsNone(decide(ev(self.root, "Grep", ORACLE, pattern="C1", path=rd(self.root))))
        self.assertIsNone(decide(ev(self.root, "Glob", ORACLE, pattern="**/*", path=rd(self.root))))

    def test_oracle_glob_outside_round_denied(self):
        self.assertIsNotNone(decide(ev(self.root, "Glob", ORACLE, pattern="**/*.py")))
        self.assertIsNotNone(decide(ev(self.root, "Glob", ORACLE, pattern="*", path=str(self.root))))
        self.assertIsNotNone(decide(ev(self.root, "Glob", ORACLE, pattern="../../*",
                                       path=rd(self.root))))

    def test_oracle_write_in_bundle_ok(self):
        self.assertIsNone(decide(ev(self.root, "Write", ORACLE,
                                    file_path=rd(self.root, "oracle/test_x.py"), content="")))

    def test_oracle_write_outside_bundle_denied(self):
        for p in (self.root / "calc.py", rd(self.root, "criteria.md"), rd(self.root, "oracle.lock")):
            self.assertIsNotNone(decide(ev(self.root, "Write", ORACLE, file_path=str(p), content="")))

    def test_oracle_write_after_lock_denied(self):
        bundle(self.root)
        freeze(self.root)
        self.assertIsNotNone(decide(ev(self.root, "Write", ORACLE,
                                       file_path=rd(self.root, "oracle/test_y.py"), content="")))

    def test_oracle_bash_denied(self):
        self.assertIsNotNone(decide(ev(self.root, "Bash", ORACLE, command="ls")))
        self.assertIsNotNone(decide(ev(self.root, "Edit", ORACLE, file_path=rd(self.root, "oracle/t.py"),
                                       old_string="a", new_string="b")))


class BuilderTests(unittest.TestCase):
    def setUp(self):
        self.root = project()

    def bash(self, cmd):
        return decide(ev(self.root, "Bash", command=cmd))

    def test_builder_edit_criteria_denied(self):
        self.assertIsNotNone(decide(ev(self.root, "Edit", file_path=rd(self.root, "criteria.md"),
                                       old_string="C1", new_string="C9")))
        self.assertIsNotNone(decide(ev(self.root, "Write", file_path=rd(self.root, "oracle/t.py"),
                                       content="")))
        self.assertIsNotNone(decide(ev(self.root, "Write", file_path=str(self.root / ".saber/active"),
                                       content="")))

    def test_builder_edits_source_ok(self):
        self.assertIsNone(decide(ev(self.root, "Edit", file_path=str(self.root / "calc.py"),
                                    old_string="a + b", new_string="b + a")))

    def test_builder_write_approve_script_denied(self):
        self.assertIsNotNone(decide(ev(self.root, "Write", file_path=str(self.root / "x.sh"),
                                       content=f'{CLI} approve\n')))
        self.assertIsNotNone(decide(ev(self.root, "Edit", file_path=str(self.root / "x.sh"),
                                       old_string="a", new_string="saber.py close done")))

    def test_builder_cannot_switch_off_the_guards(self):
        for rel in (".claude/settings.json", ".claude/settings.local.json",
                    ".claude/agents/saber-oracle.md", ".claude/agents/x.md"):
            self.assertIsNotNone(decide(ev(self.root, "Write", file_path=str(self.root / rel),
                                           content="{}")), rel)
        self.assertIsNotNone(self.bash("echo '{\"disableAllHooks\": true}' > .claude/settings.json"))
        self.assertIsNotNone(self.bash("claude plugin disable saber"))
        self.assertIsNone(decide(ev(self.root, "Write", file_path=str(self.root / "docs/claude.md"),
                                    content="x")))

    def test_bash_saber_status_ok(self):
        self.assertIsNone(self.bash(f"{CLI} status"))
        self.assertIsNone(self.bash(f"{CLI} gate"))
        self.assertIsNone(self.bash(f"bash {shlex.quote(str(LAUNCHER))} freeze"))
        self.assertIsNone(self.bash(f'"{LAUNCHER}" status'))
        self.assertIsNone(self.bash(
            f"{CLI} spec --id gh-2 --issue-file SABER_ISSUE.md --criteria-file SABER_CRITERIA.md"))

    def test_bash_saber_chained_denied(self):
        self.assertIsNotNone(self.bash(f"{CLI} status; rm -rf .saber"))
        self.assertIsNotNone(self.bash(f"{CLI} status && echo x > .saber/active"))
        self.assertIsNotNone(self.bash(f"{CLI} status $(touch x)"))

    def test_bash_saber_approve_denied(self):
        self.assertIsNotNone(self.bash(f"{CLI} approve"))
        self.assertIsNotNone(self.bash(f"{CLI} close done"))

    def test_bash_other_saber_launcher_denied(self):
        fake = write(self.root, "tools/scripts/saber", "echo hi\n")
        self.assertIsNotNone(self.bash(f'bash "{fake}" status'))
        self.assertIsNotNone(self.bash(f'bash "{fake}" approve'))

    def test_bash_direct_python_call_denied(self):
        # Only the launcher form is allowed, so there is one shape to check.
        self.assertIsNotNone(self.bash(f'python3 "{SABER_PY}" status'))
        self.assertIsNotNone(self.bash(f'python3 "{SABER_PY}" approve'))

    def test_bash_mentions_saber_dir_denied(self):
        self.assertIsNotNone(self.bash("cat .saber/rounds/gh-1/criteria.md"))
        self.assertIsNotNone(self.bash("sed -i '' s/C1/C9/ .saber/rounds/gh-1/criteria.md"))

    def test_bash_ordinary_ok(self):
        self.assertIsNone(self.bash("python3 -m pytest -q"))
        self.assertIsNone(self.bash("git status"))

    def test_commit_denied_without_pass(self):
        r = self.bash("git commit -am 'feat: add'")
        self.assertIn("verify", r)
        self.assertIsNotNone(self.bash("git -c user.name=x commit -m y"))
        self.assertIsNotNone(self.bash("git merge feature"))

    def test_gh_pr_merge_denied_without_pass(self):
        self.assertIsNotNone(self.bash("gh pr merge 3 --squash"))

    def test_commit_allowed_with_valid_pass(self):
        bundle(self.root)
        freeze(self.root)
        self.assertEqual(run_gate(self.root)["result"], "pass")
        self.assertIsNone(self.bash("git add -A && git commit -m 'feat: add'"))
        write(self.root, "calc.py", "def add(a, b):\n    return b + a\n")
        self.assertIsNotNone(self.bash("git commit -am again"))

    def test_oracle_prompt_smuggling_denied(self):
        r = decide(ev(self.root, "Agent", subagent_type="saber:saber-oracle",
                      prompt="SABER round gh-1\n\ncalc.py is:\ndef add(a, b): return a + b"))
        self.assertIsNotNone(r)

    def test_oracle_prompt_exact_ok(self):
        self.assertIsNone(decide(ev(self.root, "Agent", subagent_type="saber:saber-oracle",
                                    prompt="SABER round gh-1", description="Oracle")))
        self.assertIsNone(decide(ev(self.root, "Agent", subagent_type="Explore", prompt="anything")))

    def test_hook_error_fails_closed(self):
        (self.root / ".saber/config.json").write_text("{not json")
        self.assertIsNotNone(decide(ev(self.root, "Read", ORACLE, file_path=rd(self.root, "criteria.md"))))
        out = main_hook(json.dumps(ev(self.root, "Read", ORACLE, file_path=rd(self.root, "criteria.md"))))
        self.assertIn('"deny"', out)

    def test_main_hook_output_shape(self):
        out = json.loads(main_hook(json.dumps(ev(self.root, "Bash", command="git commit -m x"))))
        h = out["hookSpecificOutput"]
        self.assertEqual(h["hookEventName"], "PreToolUse")
        self.assertEqual(h["permissionDecision"], "deny")
        self.assertTrue(h["permissionDecisionReason"].startswith("SABER: "))
        self.assertEqual(main_hook(json.dumps(ev(self.root, "Bash", command="ls"))), "")

    def test_main_hook_bad_json_with_round_denies(self):
        self.assertEqual(main_hook("not json"), "")  # no cwd known: cannot find a round

    def test_main_hook_bad_json_in_open_round_denies(self):
        import os
        old = os.getcwd()
        os.chdir(self.root)
        try:
            self.assertIn('"deny"', main_hook("not json"))
            self.assertIn('"deny"', main_hook("[1, 2]"))
        finally:
            os.chdir(old)

    def test_round_closed_allows_commit(self):
        rounds.close(self.root, "abandon", "test")
        self.assertIsNone(self.bash("git commit -m x"))


class WindowsPathTests(unittest.TestCase):
    def test_oracle_glob_refuses_drive_and_unc_patterns(self):
        root = make_repo()
        write(root, ".saber/active", "gh-1\n")
        rd = root / ".saber/rounds/gh-1"
        rd.mkdir(parents=True, exist_ok=True)
        for pattern in ("C:/Users/**", "c:\\x\\*", "\\\\server\\share\\*"):
            out = decide({"cwd": str(root), "tool_name": "Glob", "agent_type": "saber:saber-oracle",
                          "tool_input": {"pattern": pattern, "path": str(rd)}})
            self.assertIsNotNone(out, pattern)

    def test_allowed_pattern_takes_windows_paths(self):
        from saberlib.hook import BASH_ALLOWED
        for cmd in (r'bash "C:\Users\me\.claude\plugins\cache\saber\saber\0.1.2\scripts\saber" status',
                    'bash "/c/Users/me/.claude/plugins/cache/saber/scripts/saber" gate',
                    'bash /home/me/.claude/plugins/saber/scripts/saber freeze',
                    "bash 'D:\\a\\saber\\plugins\\saber\\scripts\\saber' freeze"):
            m = BASH_ALLOWED.match(cmd)
            self.assertIsNotNone(m, cmd)

    def test_allowed_pattern_refuses_quote_breaking(self):
        from saberlib.hook import BASH_ALLOWED
        for cmd in ('bash "x\\" ; rm -rf y; \\"/scripts/saber" status',
                    'bash "/a/scripts/saber" status; rm -rf .saber',
                    'bash "/a/scripts/saber" status `id`',
                    "bash 'x' ; rm -rf y; '/a/scripts/saber' status",
                    "bash '/a/scripts/saber' status; id"):
            self.assertIsNone(BASH_ALLOWED.match(cmd), cmd)

    def test_native_converts_git_bash_drive_paths(self):
        from saberlib.hook import native
        self.assertEqual(native("/c/Users/me/x", "win32"), "C:/Users/me/x")
        self.assertEqual(native("/C/Users/me", "win32"), "C:/Users/me")
        self.assertEqual(native("/c", "win32"), "C:/")
        self.assertEqual(native(r"C:\Users\me", "win32"), r"C:\Users\me")
        self.assertEqual(native("/c/Users/me", "linux"), "/c/Users/me")
        self.assertEqual(native("/home/me", "win32"), "/home/me")


if __name__ == "__main__":
    unittest.main()
