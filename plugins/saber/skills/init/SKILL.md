---
name: init
description: Set up SABER in this repository - the project's test command, the Oracle's test command, the contract files the blind Oracle may read, and an optional service to start for HTTP tests. Use when the user says "set up saber", runs /saber:init, or starts /saber:spec in a repo without .saber/config.json.
---

# SABER init

SABER keeps its state in `.saber/` at the repository root. This step writes `.saber/config.json`.
It opens no round, so nothing is gated yet.

1. Look at the repository to propose values. Read the manifest files that exist (`package.json`,
   `pyproject.toml`, `setup.cfg`, `pom.xml`, `build.gradle*`, `go.mod`, `Cargo.toml`, `Makefile`) and
   the README.
   - Use the Python command that really works on this machine: check `python3 --version`, then
     `python --version`, then `py -3 --version`, and write that name in the commands (on Windows it
     is usually `python`). The commands run in bash (Git Bash on Windows), so write them in POSIX
     shell form.
   - **builder_test**: the command that runs the project's own tests, e.g. `npm test`,
     `python3 -m pytest -q`, `mvn -B -q verify`, `go test ./...`, `cargo test`.
   - **oracle_test**: the command that runs the Oracle's bundle folder. `{bundle}` is replaced with
     the bundle's absolute path, e.g. `python3 -m pytest -q {bundle}`, `npx vitest run {bundle}`,
     `python3 -m unittest discover -s {bundle} -p 'test_*.py'`. The bundle is black-box: for a
     service it calls HTTP at `$SABER_URL`; for a library or CLI it uses only the public interface.
   - **contract**: globs (relative to the root) of what the Oracle may read: the API spec
     (`openapi.yaml`), the README, `docs/*`, public type stubs. Never the implementation or its tests.
   - **service** (only for HTTP services): the start command and the URL the tests call.
2. Show the proposal to the user and ask them to confirm or change it. Do not write before they agree.
3. Write it with one plain command (no `;`, `|`, `&`, `$`, backticks or redirects: the SABER hook
   refuses anything else that touches `.saber/`):

   ```bash
   bash "${CLAUDE_PLUGIN_ROOT}/scripts/saber" init --builder-test "<cmd>" --oracle-test "<cmd>" --contract "<glob>" --contract "<glob>"
   ```

   Add `--service-start "<cmd>" --service-url "<url>"` for a service, and `--force` to replace an
   existing config. If a command needs a pipe or `$`, write the rest and tell the user to edit that
   field in `.saber/config.json` by hand.
4. Suggest committing `.saber/config.json`, and tell the user the next step is `/saber:spec <issue>`.
