---
name: status
description: Show the open SABER round - its criteria, whether they are approved, whether the Oracle bundle is frozen, the last verdict and whether the release gate is open. Use when the user runs /saber:status or asks where a SABER round stands or why a commit was refused.
---

# SABER Status

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/saber.py" status
```

Run it and summarise the output for the user in a few lines, ending with the next step:
`/saber:spec` (no round), `/saber:approve` (criteria not approved), build then `/saber:verify`
(no verdict, a failing verdict, or code changed since the pass), or commit and `/saber:close done`
(release open).
