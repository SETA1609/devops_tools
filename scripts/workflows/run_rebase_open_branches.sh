#!/usr/bin/env bash
# Rebase each open pull request of the current checkout's repository onto its target branch:
# TARGET_BRANCH, or the main branch from the settings when it is empty.
# Usage: DEVOPS_TOOLS_VERSION=<sha> GITHUB_TOKEN=<token> [SETTINGS_FILE=<path>] \
#        [TARGET_BRANCH=<name>] run_rebase_open_branches.sh
set -euo pipefail
settings_arguments=()
if [ -n "${SETTINGS_FILE:-}" ]; then settings_arguments=(--settings-file "$SETTINGS_FILE"); fi
target_arguments=()
if [ -n "${TARGET_BRANCH:-}" ]; then target_arguments=(--target "$TARGET_BRANCH"); fi
uvx --from "git+https://github.com/SETA1609/devops_tools@$DEVOPS_TOOLS_VERSION" \
    devops-tools rebase-open-branches "${settings_arguments[@]}" "${target_arguments[@]}"
