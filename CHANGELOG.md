# Changelog

Newest first. Each entry names its issue from `issues.md`.

## Unreleased

### Issue 13: Close merged issues on a protected base branch

- Workflow: `close-merged-issue.yml` takes an optional `push-token` secret and pushes with it, for a protected base branch that rejects `GITHUB_TOKEN`.
- `close_merged_issue.sh`: a push rejected while the base branch did not move fails at once with a message naming `push-token`, instead of retrying as if it had lost a race.
### Issue 12: Story branches, the directory as status, and flushed closed issues

- Settings: `closed-issues-directory`, `issue-status-lines`, `story-id-pattern`, `story-closed-checklist`, `flush-closed-issues-at` (a whole number), and `story-branch-pattern`. All are opt-in; the defaults keep the old behaviour.
- `close-merged-issue`: without status lines, a merged issue always closes, loses its `Status` line, and gets its `Merged:` line under the heading. It can tick the issue in its story's `**Closed issues:**` checklist and flush the ticked closed files once the closed directory is full.
- `roadmap-order`: reads the closed directory from the settings, takes an issue's status from its directory without status lines, counts every ticked issue as finished, and finds stories with `story-id-pattern`.
- `changelog-fragments check`: a branch matching `story-branch-pattern` needs no fragment.
- `status-report`: an open issue file without a `Status` line reads as `todo`.
- Workflow: `rebase-open-branches.yml` takes `target-branch`.

### Issue 11: One file per issue, closed when its pull request merges

- Settings: `issues-directory` makes `roadmap-order` and `status-report` read one Markdown file per issue from its `open` and `done` subdirectories.
- `close-merged-issue`: moves the issue named by a merged branch to `done` with its `Merged:` line when its status is `review`, and regenerates the roadmap story table. An issue in another status stays open.
- Workflow: reusable `close-merged-issue.yml` runs it after a merge and commits to the base branch, retrying from the latest base branch when a push loses a race.
- Workflows: every `run:` step now calls a committed script in `scripts/workflows/`. Reusable workflows check this repository out at the pinned commit beside the calling repository, which is checked out under `calling-repository/`. `tests/test_workflows.py` fails on inline scripting.

## v0.3.0 (2026-11-04)

The rebase can regenerate the roadmap story table instead of merging it line by line.

### Issue 10: Regenerate the roadmap table when rebasing

- `rebase-open-branches`: with the new setting `regenerate-roadmap-on-rebase = true`, the roadmap file goes through a merge driver that takes the main branch's generated story table and merges the rest of the file as usual; after each rebased branch the table is regenerated from the story files and committed when it changed. A conflict outside the table still stops the branch. Off by default.
- `roadmap_order`: `split_story_table` and `regenerate_roadmap_story_table`, used by the rebase.
- Settings: a boolean value (`true`/`false`) is accepted for boolean settings.

## v0.2.0 (2026-11-01)

The toolchain container runner with a shared base image, the agent container with a start script that installs declared plugins, and the skills (status report, roadmap order, fetch docs) as a Claude Code plugin.

### Issue 9: Ship the skills as a Claude Code plugin

- `devops-tools status-report`, `roadmap-order`, and `fetch-docs`, reading paths and the issue ID pattern from new optional settings: `stories-directory`, `roadmap-file`, `focus-file`, `docs-cache-directory`.
- The repository is a Claude Code marketplace (`.claude-plugin/marketplace.json`) whose plugin is the repository root, with skills `status-report`, `roadmap-order`, and `fetch-docs` that run `uvx --from "${CLAUDE_PLUGIN_ROOT}" devops-tools …`.

### Issue 7: Agent container with a start script

- `devops-tools container agent [--keep-cache] [--rebuild-image] [command...]` builds the shipped agent image (Node, Claude Code, an `agent` user with the host's ids) on the project image and runs it with the home in a named volume (`personal-agent-home` by default).
- Its start script installs, on every start, the marketplaces and enabled plugins from `.claude/settings.json` that are missing (`claude plugin marketplace add owner/repo#ref`, `claude plugin install`), then runs `agent-setup-commands`; a failed step is reported and retried next start.
- Settings `agent-home-volume`, `agent-setup-commands`, `agent-claude-code-version`. The shipped images now live in `container_images/base/` and `container_images/agent/`, each tagged by its own content hash.

### Issue 8: Shared base image

- The package ships `devops-tools-base` (Ubuntu, git, python3, uv, a uv-managed Python 3.13, and an entrypoint) and no language toolchain. `devops-tools container` builds it locally, tagged with the package version and a content hash, and passes it to the project build as `BASE_IMAGE`; `image` always rebuilds it.
- A project Dockerfile must declare `ARG BASE_IMAGE` and build its final stage `FROM ${BASE_IMAGE}`, adding only its own toolchain (C, C++, Java, Go, Zig, ...). The runner refuses one that does not.

### Issue 6: Toolchain container runner

- `devops-tools container <action>`: `image`, `exec`, `shell`, `prune`, `clean`, and commands named in `[tool.devops-tools.container.commands]`, each logged to `cache/logs/`.
- Settings table `[tool.devops-tools.container]`: image name, Dockerfile, toolchain version file checked against the Dockerfile's `ARG` and extra `version-pins`, cache variable and opt-in cache volume (`--keep-cache`), read-only symlink mounts, clean and protected directories.
- The checkout is mounted at its host path, with its git directory when that lives outside (worktrees, submodules), and `safe.directory` set for it.

## v0.1.0 (2026-11-01)

First release: run logs, log pruning, the three repository workflow tools with settings, and their reusable workflows.

### Issue 4: Reusable workflows

- Reusable workflows `rebase-open-branches.yml`, `changelog-fragments.yml`, and `submodule-pins.yml` (`workflow_call`). Each takes `devops-tools-version` (a full commit SHA, checked before use) and, where settings apply, `settings-file`, installs uv with a pinned `astral-sh/setup-uv`, and runs `uvx --from git+…@<sha> devops-tools …`.
- `tests/test_workflows.py`: every action is pinned to a SHA with a version comment, every workflow declares its permissions, no `${{ }}` inside `run:` scripts, and the reusable workflows check the version first.
- Contributor rules: release tags `vX.Y.Z`, and What/When/Then docstrings on every test.

### Issue 3: Rebase fixes for squash merges, worktrees, and added lines

- `rebase-open-branches` skips a branch whose every changed file already has the branch's content in the main branch, as after a squash merge, instead of replaying it into conflicts.
- It never moves a local branch that is checked out in another worktree; it says which worktree.
- Setting `keep-both-added-lines`: a list of gitattributes patterns whose added-lines conflicts are resolved like the changelog's, both sides kept, the branch's first.

### Issue 2: Move the repository workflow scripts

- Settings: a `[tool.devops-tools]` table in `pyproject.toml` (or `--settings-file`) sets the main branch, the issue ID pattern, the changes directory, and the changelog file. Unknown keys and bad patterns are errors.
- `devops-tools rebase-open-branches`: rebases open pull requests onto the main branch and pushes with `--force-with-lease`; keeps both sides of a changelog conflict where both only added lines. Git runs the merge driver as `python -I -m devops_tools.rebase_open_branches`, so it works from a uvx install.
- `devops-tools changelog-fragments check|preview|release`: one fragment per issue, moved into the changelog at a release. Branch names match the issue ID pattern ignoring case.
- `devops-tools check-submodule-pins`: every submodule pin must be a commit on its upstream branch.

### Issue 1: Run logs and log pruning

- Package `devops-tools` (import `devops_tools`), standard library only at runtime; uv, ruff, and pytest for development; CI runs tests, lint, and the format check.
- Run log: every output line of a wrapped command gets a UTC timestamp and a stream tag (`out`, `err`, `run`) and goes to the terminal and one log file per run, which ends with the command line, exit code, and duration. `run_with_run_log` wraps a project's own subcommand the same way.
- Log pruning: all run logs, or those older than N days; never other files, subdirectories, symlinks, or the current run's log.
- CLI: `devops-tools [--log-directory DIR] run <name> [--] <command...>` and `prune-logs [--older-than-days N]`.
