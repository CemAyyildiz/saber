# SABER

[![test](https://github.com/CemAyyildiz/saber/actions/workflows/test.yml/badge.svg)](https://github.com/CemAyyildiz/saber/actions/workflows/test.yml)

**The agent that writes the code never approves it.**

![A SABER round: criteria approved, the Oracle's blind tests pass, a one-line round() edit breaks C4, the gate refuses the release until it is fixed](docs/demo.gif)

<sub>A real round on a small Python service, shortened. The bad `round()` edit was made by hand
after the pass, to show the gate at work.</sub>

SABER is a Claude Code plugin for shipping features with an independent check built in. Claude
writes the code. A second, *blind* agent, the Oracle, writes acceptance tests without ever seeing
that code. Commit and merge stay closed until both test sets pass. Everything runs on your machine:
no server, no cloud account, no CI setup.

SABER is named after the five steps of a round:

| Step | Who | What happens |
|---|---|---|
| **S**pec | Claude (Planner) | Turns an issue into acceptance criteria `C1…Cn`, each observable from outside and tagged `#<id>/C<n>`. |
| **A**pprove | **You** | You review the criteria and freeze them. From now on nobody can change them. |
| **B**uild | Claude (Builder) | Writes the code and at least one test of its own per criterion. |
| **E**xamine | Oracle + gate | The Oracle reads only the criteria and your contract (API spec, README, docs) and writes black-box tests. They are frozen, then a deterministic gate runs your tests and the Oracle's. |
| **R**elease | Gate | On a pass, commit and merge open for exactly that state of the code. |

It is the PROVE method (built for the GitLab AI Hackathon 2026 on the GitLab Duo Agent Platform)
brought into Claude Code, without the GitLab and cloud infrastructure it ran on there.

## Install

In Claude Code:

```text
/plugin marketplace add CemAyyildiz/saber
/plugin install saber@saber
```

Requirements: Python 3.9 or newer, `git`, `bash`, and optionally the GitHub CLI `gh` (to read
issues). Runs on macOS, Linux and Windows. On Windows, `bash` is Git Bash from Git for Windows,
which Claude Code needs there anyway. SABER finds Python as `python3`, `python` or `py -3` and skips
the Microsoft Store placeholder. If it finds none while a round is open, it refuses tool calls
rather than letting them through unchecked. Every push is tested on all three systems.

## Quick start

```text
/saber:init                    # once per repo: test commands and contract files
/saber:spec 42                 # GitHub issue #42 (or: /saber:spec "add a loyalty discount")
/saber:approve                 # you freeze the criteria
… Claude builds the feature and its tests …
/saber:verify                  # the Oracle writes its tests, the gate runs everything
git commit …                   # allowed only after a pass, for that exact code
/saber:close done              # you end the round
```

`/saber:status` shows where the round stands at any time. `/saber:close abandon <reason>` ends a
round that should not go on.

## What is enforced

A `PreToolUse` hook checks every tool call while a round is open:

- **The Oracle is blind.** When you approve the criteria, SABER copies the files matching your
  `contract` globs into the round. The Oracle reads only that copy, the criteria, the issue and
  `.saber/config.json`, so later edits by the Builder to the README or API spec cannot steer it.
  Reading or searching anything else is refused. It has no
  shell, it writes only into its bundle folder, and only until the bundle is frozen. It is launched
  with the exact prompt `SABER round <id>`, so the Builder cannot slip code into it.
- **Frozen means frozen.** No agent can write to `.saber/`, and the config cannot be rewritten
  while a round is open. Only SABER's own commands change it,
  and the two human steps (`approve`, `close`) run only when you type them.
- **The release gate.** `git commit`, `git merge` and `gh pr merge` are refused until the last
  verdict is a pass and the criteria, the Oracle bundle and the code are exactly what that verdict
  saw. Change one line after a pass and you have to verify again.
- **No switching it off from inside.** While a round is open, agents cannot edit Claude Code
  settings or agent files (`.claude/settings*.json`, `.claude/agents/`, in the project or your home
  folder) or run `claude plugin …`.
- **Fail closed.** If the hook errors while a round is open, it refuses.
- With no open round, SABER does nothing: your normal commits are never blocked.

## Configuration: `.saber/config.json`

```json
{
  "builder_test": "python3 -m pytest -q",
  "oracle_test": "python3 -m pytest -q {bundle}",
  "contract": ["openapi.yaml", "README.md", "docs/*"],
  "service": {"start": "python3 app.py", "url": "http://127.0.0.1:8000"},
  "bundle_denylist": ["conftest.py", "setup.py", "__init__.py", "package.json"]
}
```

- `builder_test`: your project's own test command.
- `oracle_test`: runs the Oracle's bundle; `{bundle}` becomes its absolute path (with forward
  slashes on Windows).
- Commands run in `bash` on every system, so write them in POSIX shell form. Use the Python
  command that works on your machine (`python` on most Windows installs).
- `contract`: what the Oracle may read. Keep implementation and tests out of it.
- `service` (optional): for HTTP services. The gate checks that nothing already answers at `url`,
  starts the service with `PORT` set to the URL's port, waits for it to answer, runs the Oracle's
  tests with `SABER_URL` set, and stops it.

## The record: `.saber/`

Commit it. It is the evidence of every round:

```text
.saber/config.json
.saber/rounds/<id>/issue.md          the request
.saber/rounds/<id>/criteria.md       the approved criteria
.saber/rounds/<id>/criteria.lock     their hash at approval
.saber/rounds/<id>/contract/         the contract files as they were at approval
.saber/rounds/<id>/oracle/           the Oracle's frozen tests
.saber/rounds/<id>/oracle.lock       the bundle's manifest at freeze
.saber/rounds/<id>/rejected/<n>/     bundles the freeze step refused
.saber/rounds/<id>/verdicts/<n>.json every gate run, with the hashes it relied on
.saber/rounds/<id>/closed.json       how and why the round ended
```

## Limits

- **It stops the agent, not you.** Hooks run on your machine and you can turn them off. SABER is
  about the agent not approving itself, not about distrusting the person at the keyboard.
- **Command matching is best effort.** A commit hidden inside a script file the agent wrote could
  slip past the pattern check. The hash checks still catch any change to criteria, bundle or code
  after a verdict, and the record shows what happened. A trust anchor outside your machine
  (a required GitHub Actions check) is the planned next step.
- **Test-runner config is watched, not frozen.** The Oracle's tests run with your project's test
  runner, whose config (`conftest.py`, `pyproject.toml`, `package.json`, `vitest.config.*`, …) the
  Builder may need to change. SABER records those files at approval and every verdict lists any
  that changed since, so you can check they do not skip the Oracle's tests.
- **Good criteria matter.** The Oracle tests what the criteria say. If they miss a case, so do the
  tests.

## Development

```bash
cd plugins/saber
python3 -m unittest discover -s tests -t .
```

Load your working copy into Claude Code with `claude --plugin-dir plugins/saber`.

## License

MIT. See `LICENSE`.
