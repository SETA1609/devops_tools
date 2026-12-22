"""
Close the issue of a merged pull request, for projects that keep one file per issue:
    devops-tools close-merged-issue [--repository PATH] [--settings-file PATH]
        --branch NAME --pull-request-number N --merge-date YYYY-MM-DD
The issue comes from the branch name. With status lines (the default), an issue in `review`
moves from `<issues-directory>/open` to the closed directory (`closed-issues-directory`, `done`
by default) with `Status: done` and a `Merged:` line; any other status stays open, so a pull
request that finishes only part of an issue does not close it. With `issue-status-lines =
false`, the directory is the status: the issue always moves, its `Status` line is dropped, and
a `Merged:` line follows its heading. With `story-closed-checklist`, the closed issue is ticked
in its story file; with `flush-closed-issues-at`, the closed issue files that are ticked in
their story are deleted once the closed directory holds that many. The story table in the
roadmap file is regenerated either way. Nothing is committed.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from devops_tools.changelog_fragments import compile_fragment_patterns
from devops_tools.constants import (
    EXIT_CODE_USAGE_ERROR,
    ISSUE_HEADING_LINE,
    ISSUE_MERGED_LINE_PREFIX,
    ISSUE_STATUS_LINE,
    MERGE_DATE_PATTERN,
    OPEN_ISSUES_DIRECTORY_NAME,
    STORY_CLOSED_CHECKLIST_HEADING,
    STORY_CLOSED_CHECKLIST_LINE,
    STORY_FILES_SKIPPED,
    STORY_HEADING,
)
from devops_tools.container import find_repository_root
from devops_tools.exceptions import RepositorySettingsError
from devops_tools.models import RepositorySettings
from devops_tools.roadmap_order import find_story_id_of_issue, regenerate_roadmap_story_table
from devops_tools.settings import read_repository_settings


def find_open_issue_file(open_directory: Path, issue_id: str) -> Path | None:
    """
    The file of `issue_id` in `open_directory`, ignoring case: branch names are lowercase.
    """
    for issue_file in sorted(open_directory.glob("*.md")):
        if issue_file.stem.lower() == issue_id.lower():
            return issue_file
    return None


def build_closed_issue_text(
    issue_text: str, settings: RepositorySettings, pull_request_number: int, merge_date: str
) -> str | None:
    """
    The text of the closed issue file, or None when the issue stays open: with status lines,
    only an issue in `review` closes; without them, every issue closes and loses any `Status`.
    """
    merged_line = f"{ISSUE_MERGED_LINE_PREFIX}#{pull_request_number}, {merge_date}"
    status_match = ISSUE_STATUS_LINE.search(issue_text)
    if settings.issue_status_lines:
        if status_match is None or status_match.group("status") != "review":
            return None
        return (
            issue_text[: status_match.start()]
            + f"- Status: done\n{merged_line}"
            + issue_text[status_match.end() :]
        )
    lines = [
        line for line in issue_text.splitlines(keepends=True) if not ISSUE_STATUS_LINE.match(line)
    ]
    heading_index = next(
        (index for index, line in enumerate(lines) if ISSUE_HEADING_LINE.match(line.rstrip("\n"))),
        -1,
    )
    lines.insert(heading_index + 1, merged_line + "\n")
    return "".join(lines)


def find_story_file(stories_directory: Path, story_id: str) -> Path | None:
    """
    The story file whose `## <story-id> <title>` heading names the story.
    """
    for story_file in sorted(stories_directory.glob("*.md")):
        if story_file.name in STORY_FILES_SKIPPED:
            continue
        story_text = story_file.read_text(encoding="utf-8")
        if any(
            story_match.group("story_id") == story_id
            for story_match in STORY_HEADING.finditer(story_text)
        ):
            return story_file
    return None


def add_closed_checklist_line(story_text: str, checklist_line: str) -> str:
    """
    The story text with `checklist_line` after the last line of its closed checklist, or with
    a new checklist at the end when the story has none.
    """
    lines = story_text.splitlines(keepends=True)
    heading_index = next(
        (
            index
            for index, line in enumerate(lines)
            if line.strip() == STORY_CLOSED_CHECKLIST_HEADING
        ),
        None,
    )
    if heading_index is None:
        separator = "" if not story_text or story_text.endswith("\n") else "\n"
        return f"{story_text}{separator}\n{STORY_CLOSED_CHECKLIST_HEADING}\n\n{checklist_line}\n"
    insert_index = heading_index + 1
    while insert_index < len(lines) and not lines[insert_index].strip():
        insert_index += 1
    while insert_index < len(lines) and lines[insert_index].startswith("- ["):
        insert_index += 1
    if insert_index == heading_index + 1:
        lines.insert(insert_index, "\n")
        insert_index += 1
    if insert_index > 0 and not lines[insert_index - 1].endswith("\n"):
        lines[insert_index - 1] += "\n"
    lines.insert(insert_index, checklist_line + "\n")
    return "".join(lines)


def tick_issue_in_story(
    repository: Path,
    settings: RepositorySettings,
    issue_id: str,
    issue_title: str,
    pull_request_number: int,
    merge_date: str,
) -> str:
    """
    Add the closed issue to its story's closed checklist, and return what happened in one line.
    """
    story_id = find_story_id_of_issue(issue_id, settings.story_id_pattern)
    story_file = find_story_file(repository / settings.stories_directory, story_id)
    if story_file is None:
        return f"{issue_id}: no story file with the heading ## {story_id}; nothing ticked"
    story_text = story_file.read_text(encoding="utf-8")
    if any(
        checklist_match.group("issue_id") == issue_id
        for checklist_match in STORY_CLOSED_CHECKLIST_LINE.finditer(story_text)
    ):
        return f"{issue_id}: already ticked in {story_file.name}"
    checklist_line = f"- [x] `{issue_id}` {issue_title} (#{pull_request_number}, {merge_date})"
    story_file.write_text(add_closed_checklist_line(story_text, checklist_line), encoding="utf-8")
    return f"{issue_id}: ticked in {story_file.name}"


def flush_closed_issues(repository: Path, settings: RepositorySettings) -> str | None:
    """
    Once the closed directory holds `flush-closed-issues-at` files, delete those whose issue is
    ticked in its story's closed checklist. Return what happened in one line, or None.
    """
    if not settings.flush_closed_issues_at:
        return None
    closed_directory = repository / settings.issues_directory / settings.closed_issues_directory
    closed_files = sorted(closed_directory.glob("*.md"))
    if len(closed_files) < settings.flush_closed_issues_at:
        return None
    ticked_issue_ids: set[str] = set()
    for story_file in (repository / settings.stories_directory).glob("*.md"):
        story_text = story_file.read_text(encoding="utf-8")
        ticked_issue_ids.update(
            checklist_match.group("issue_id")
            for checklist_match in STORY_CLOSED_CHECKLIST_LINE.finditer(story_text)
        )
    flushed_files = [
        closed_file for closed_file in closed_files if closed_file.stem in ticked_issue_ids
    ]
    for closed_file in flushed_files:
        closed_file.unlink()
    kept_count = len(closed_files) - len(flushed_files)
    return (
        f"flushed {len(flushed_files)} closed issue files; {kept_count} not ticked in a story stay"
    )


def close_issue_of_branch(
    repository: Path,
    settings: RepositorySettings,
    branch_name: str,
    pull_request_number: int,
    merge_date: str,
) -> str:
    """
    Move the branch's issue to the closed directory when it may close, tick it in its story,
    flush the closed directory when it is full, and return what happened, one line per step.
    Raises ValueError when the closed directory already has that issue.
    """
    branch_match = compile_fragment_patterns(settings.issue_id_pattern).branch_issue_id.match(
        branch_name
    )
    if branch_match is None:
        return f"{branch_name}: no issue ID in the branch name; nothing to close"
    issues_directory = repository / settings.issues_directory
    issue_file = find_open_issue_file(
        issues_directory / OPEN_ISSUES_DIRECTORY_NAME, branch_match.group("issue_id")
    )
    if issue_file is None:
        return f"{branch_match.group('issue_id')}: no open issue file; nothing to close"
    issue_text = issue_file.read_text(encoding="utf-8")
    closed_text = build_closed_issue_text(issue_text, settings, pull_request_number, merge_date)
    if closed_text is None:
        status_match = ISSUE_STATUS_LINE.search(issue_text)
        issue_status = status_match.group("status") if status_match else "todo"
        return f"{issue_file.stem}: status is {issue_status}, not review; it stays open"
    closed_file = issues_directory / settings.closed_issues_directory / issue_file.name
    if closed_file.exists():
        raise ValueError(f"{closed_file} already exists")
    closed_file.parent.mkdir(parents=True, exist_ok=True)
    closed_file.write_text(closed_text, encoding="utf-8")
    issue_file.unlink()
    report_lines = [f"{issue_file.stem}: closed by #{pull_request_number}"]
    if settings.story_closed_checklist:
        heading_match = next(
            (
                ISSUE_HEADING_LINE.match(line)
                for line in issue_text.splitlines()
                if ISSUE_HEADING_LINE.match(line)
            ),
            None,
        )
        issue_title = heading_match.group("title").strip() if heading_match else issue_file.stem
        report_lines.append(
            tick_issue_in_story(
                repository,
                settings,
                issue_file.stem,
                issue_title,
                pull_request_number,
                merge_date,
            )
        )
    flush_report = flush_closed_issues(repository, settings)
    if flush_report is not None:
        report_lines.append(flush_report)
    return "\n".join(report_lines)


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="devops-tools close-merged-issue",
        description="Move the issue of a merged pull request to done and regenerate the roadmap.",
    )
    parser.add_argument("--repository", type=Path, help="Checkout to edit (default: git top level)")
    parser.add_argument(
        "--settings-file",
        type=Path,
        help="pyproject.toml with [tool.devops-tools] (default: the repository's own)",
    )
    parser.add_argument("--branch", required=True, help="The merged pull request's head branch")
    parser.add_argument("--pull-request-number", required=True, type=int)
    parser.add_argument("--merge-date", required=True, help="YYYY-MM-DD")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    arguments = parse_arguments(list(sys.argv[1:] if argv is None else argv))
    if not MERGE_DATE_PATTERN.fullmatch(arguments.merge_date):
        print(f"--merge-date must be YYYY-MM-DD, got: {arguments.merge_date}", file=sys.stderr)
        return EXIT_CODE_USAGE_ERROR
    repository = (
        arguments.repository.resolve()
        if arguments.repository is not None
        else find_repository_root(Path.cwd())
    )
    try:
        settings = read_repository_settings(repository, arguments.settings_file)
    except RepositorySettingsError as settings_error:
        print(settings_error, file=sys.stderr)
        return EXIT_CODE_USAGE_ERROR
    if not settings.issues_directory:
        print("close-merged-issue needs the issues-directory setting", file=sys.stderr)
        return EXIT_CODE_USAGE_ERROR
    try:
        print(
            close_issue_of_branch(
                repository,
                settings,
                arguments.branch,
                arguments.pull_request_number,
                arguments.merge_date,
            )
        )
        regenerate_roadmap_story_table(repository, settings)
    except (ValueError, OSError) as close_error:
        print(close_error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
