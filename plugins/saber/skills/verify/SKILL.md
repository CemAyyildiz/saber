---
name: verify
description: SABER steps 4-5 (Examine and Release) - have the blind Oracle write black-box tests from the frozen criteria, freeze them, and run the deterministic gate over both test sets. Use when the user runs /saber:verify, when the code for an approved SABER round is ready, or when a commit or merge is refused by the SABER release gate.
---

# SABER Verify

You are the Builder. You never write, edit or delete anything under `.saber/`, and you never
approve your own work: the Oracle and the gate do that.

1. Check the criteria are frozen:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/saber.py" check-criteria
   ```

   If it fails, stop and tell the user (`/saber:approve` is theirs to run).
2. Check the state:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/saber.py" status
   ```

   If the Oracle bundle is already frozen, go to step 5.
3. Launch the Oracle with the Agent tool: `subagent_type` `saber-oracle` (or
   `saber:saber-oracle`, whichever your agent list shows) and a prompt that is exactly
   `SABER round <id>` and nothing else. Do not describe the code, the files or your approach: the
   hook refuses any other prompt, and the Oracle must stay blind.
4. Freeze the bundle:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/saber.py" freeze
   ```

   A `halt:<reason>` other than `already-frozen` means the bundle was rejected and moved to
   `rejected/`. Launch the Oracle once more the same way and freeze again. If it halts a second
   time, stop and report both reasons to the user.
5. Run the gate. It runs both test suites, so give the Bash call a timeout of 600000 ms; for a
   suite that takes longer than ten minutes, run it in the background and wait for it to finish:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/saber.py" gate
   ```

6. Report the verdict check by check, and repeat every `NOTE` line to the user word for word: a
   note says the test runner's config changed after approval, which the user should look at.
   - **PASS**: commit and merge are open for exactly this state of the code. Any later change closes
     them again until the next verify. Tell the user they can close the round with
     `/saber:close done` after merging.
   - **FAIL**: fix the code, not the tests. A failing Oracle test shows what a criterion needs
     from outside. Then run step 5 again (the bundle stays frozen). If you believe an Oracle test
     contradicts the approved criteria, stop and show the user the test and the criterion;
     only they can abandon the round (`/saber:close abandon <reason>`).
