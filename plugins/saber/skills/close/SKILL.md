---
name: close
description: End the open SABER round - "done" after a passing verdict, or "abandon <reason>". Only the user can run this.
disable-model-invocation: true
allowed-tools: Bash(bash *saber* close*), Bash(bash *saber* status*)
argument-hint: done | abandon <reason>
---

# SABER Close

Result:

!`bash "${CLAUDE_PLUGIN_ROOT}/scripts/saber" close $ARGUMENTS 2>&1`

Report the result above to the user in one or two sentences. Do not run `close` yourself and do
not change anything under `.saber/`. If it failed because the arguments were missing, tell them the
form is `/saber:close done` or `/saber:close abandon <reason>`. Suggest committing `.saber/` so the
round's record (criteria, Oracle bundle, verdicts, closing note) stays in the history.
