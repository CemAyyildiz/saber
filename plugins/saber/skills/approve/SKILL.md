---
name: approve
description: SABER step 2 (Approve) - the user freezes the open round's acceptance criteria. Only the user can run this.
disable-model-invocation: true
allowed-tools: Bash(python3 *saber.py* approve*), Bash(python3 *saber.py* status*)
---

# SABER Approve

Result of freezing the criteria:

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/saber.py" approve 2>&1`

Current round:

!`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/saber.py" status 2>&1`

Report the result above to the user in one or two sentences. Do not run `approve` yourself and do
not change anything under `.saber/`.

If the criteria are now approved, continue with step 3 (Build): write the code and, for every
criterion, at least one test of your own tagged `[#<id>/C<n>]`, written out literally (the gate
searches the text). When the project's tests pass, run
the `verify` skill. If the approval failed, say why and what the user can do.
