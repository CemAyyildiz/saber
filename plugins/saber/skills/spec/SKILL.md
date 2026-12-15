---
name: spec
description: SABER step 1 (Spec) - turn a GitHub issue or a feature request into tagged, testable acceptance criteria and open a SABER round. Use when the user runs /saber:spec, or asks to start a SABER round for an issue or feature.
argument-hint: <GitHub issue number | feature description>
---

# SABER Spec (the Planner)

You are the Planner. You write what "done" means. You do not write code in this step.

Request: $ARGUMENTS

1. If `.saber/config.json` does not exist, run the `init` skill first.
2. Get the issue.
   - A number: `gh issue view <n> --json number,title,body,comments`. The round id is `gh-<n>`.
   - Text: use it as the issue. The round id is a short slug: lowercase letters, digits and `-`,
     at most 40 characters (e.g. `loyalty-discount`).
3. Write two draft files at the repository root with the Write tool:
   - `SABER_ISSUE.md`: the issue title and body as you received them.
   - `SABER_CRITERIA.md`: the acceptance criteria, one per line, in this exact form:

     ```markdown
     - **C1** [#<id>/C1] Given <context> When <action> Then <observable outcome>
     ```

     Rules for criteria:
     - Each one is observable from outside: through the API, the CLI, the UI or the public
       interface. Never "function X is called" or "class Y exists".
     - Each one is small enough for one or two tests, and concrete: real values, status codes,
       messages.
     - Cover the unhappy paths the issue implies (invalid input, missing data, limits).
     - Number them C1, C2, … with no gaps. Nothing else in the file may carry a `#<id>/C` tag.
4. Open the round with one plain command:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/saber.py" spec --id <id> --issue-file SABER_ISSUE.md --criteria-file SABER_CRITERIA.md
   ```

   It moves the drafts into `.saber/rounds/<id>/` and marks the round active. If it refuses
   because another round is open, tell the user and stop.
5. Show the criteria to the user and say:
   "Review these criteria. Run `/saber:approve` to freeze them, or tell me what to change."
   If they ask for changes, rewrite both drafts and run the same `spec` command again (allowed until
   approval). Never start building before the user has run `/saber:approve`.

After approval, build: write the code and, for every criterion, at least one test of your own
tagged `[#<id>/C<n>]` in its name or a comment, written out literally (not built from a
variable): the gate searches the text. Then run `/saber:verify`.
