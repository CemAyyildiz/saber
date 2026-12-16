from __future__ import annotations

import json
import re
import unittest

from tests.helpers import PLUGIN
from saberlib.hook import ALLOWED_SUBS, BASH_ALLOWED, OWN_CLI

REPO = PLUGIN.parent.parent
SKILLS = ("init", "spec", "approve", "verify", "status", "close")
# Calls Claude makes through the Bash tool; `!` lines run at skill load and never reach the hook.
INVOKE = re.compile(r'(?<!`)bash "\$\{CLAUDE_PLUGIN_ROOT\}/scripts/saber" [^`\n]*')


def frontmatter(text: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "missing frontmatter"
    out = {}
    for line in m.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


class LayoutTests(unittest.TestCase):
    def test_manifests_agree(self):
        plugin = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())
        market = json.loads((REPO / ".claude-plugin/marketplace.json").read_text())
        self.assertEqual(plugin["name"], "saber")
        self.assertEqual(plugin["version"], "0.1.3")
        self.assertEqual(plugin["license"], "MIT")
        self.assertEqual(market["name"], "saber")
        [entry] = market["plugins"]
        self.assertEqual(entry["name"], "saber")
        self.assertEqual((REPO / entry["source"]).resolve(), PLUGIN.resolve())

    def test_skills_have_frontmatter(self):
        for name in SKILLS:
            fm = frontmatter((PLUGIN / "skills" / name / "SKILL.md").read_text())
            self.assertEqual(fm.get("name"), name)
            self.assertTrue(fm.get("description"), name)

    def test_human_steps_are_user_only(self):
        for name in ("approve", "close"):
            text = (PLUGIN / "skills" / name / "SKILL.md").read_text()
            fm = frontmatter(text)
            self.assertEqual(fm.get("disable-model-invocation"), "true")
            # `!` lines only run when the skill grants their command, and the grant stays narrow.
            self.assertEqual(fm.get("allowed-tools"),
                             f"Bash(bash *saber* {name}*), Bash(bash *saber* status*)")
            self.assertIn(f'!`bash "${{CLAUDE_PLUGIN_ROOT}}/scripts/saber" {name}', text)

    def test_skill_cli_calls_pass_the_hook(self):
        seen = set()
        for name in SKILLS:
            for call in INVOKE.findall((PLUGIN / "skills" / name / "SKILL.md").read_text()):
                call = call.strip()
                sub = call.split('" ', 1)[1].split()[0]
                if sub in ("approve", "close"):
                    continue
                seen.add(sub)
                concrete = call.replace("${CLAUDE_PLUGIN_ROOT}", str(PLUGIN))
                concrete = re.sub(r"<[^>]+>", "x", concrete)
                m = BASH_ALLOWED.match(concrete)
                self.assertIsNotNone(m, call)
                self.assertEqual((PLUGIN / "scripts/saber").resolve(), OWN_CLI)
        self.assertTrue({"spec", "freeze", "gate", "status", "check-criteria"} <= seen, seen)
        self.assertTrue(seen <= set(ALLOWED_SUBS))

    def test_oracle_agent(self):
        fm = frontmatter((PLUGIN / "agents/saber-oracle.md").read_text())
        self.assertEqual(fm["name"], "saber-oracle")
        self.assertEqual({t.strip() for t in fm["tools"].split(",")}, {"Read", "Glob", "Grep", "Write"})

    def test_hooks_json(self):
        hooks = json.loads((PLUGIN / "hooks/hooks.json").read_text())["hooks"]
        [entry] = hooks["PreToolUse"]
        self.assertNotIn("matcher", entry)
        self.assertEqual(entry["hooks"][0]["command"], 'bash "${CLAUDE_PLUGIN_ROOT}/scripts/saber" hook')

    def test_launcher_is_executable_and_python_free(self):
        import os
        launcher = PLUGIN / "scripts/saber"
        self.assertTrue(os.access(launcher, os.X_OK))
        self.assertNotIn("python3 \"${CLAUDE_PLUGIN_ROOT}", (PLUGIN / "hooks/hooks.json").read_text())
        for name in SKILLS:
            self.assertNotIn("saber.py", (PLUGIN / "skills" / name / "SKILL.md").read_text(), name)

    def test_repo_files(self):
        for rel in ("README.md", "LICENSE", ".gitignore", ".gitattributes"):
            self.assertTrue((REPO / rel).is_file(), rel)


if __name__ == "__main__":
    unittest.main()
