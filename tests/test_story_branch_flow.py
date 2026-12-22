"""
The story branch flow: the directory is an issue's status, closed issues are ticked in their
story file and flushed, the roadmap reads the ticks, and a story branch needs no fragment.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from devops_tools import close_merged_issue as CLOSE
from devops_tools import roadmap_order as ORDER
from devops_tools.changelog_fragments import check_changelog_fragments
from devops_tools.exceptions import RepositorySettingsError
from devops_tools.models import RepositorySettings
from devops_tools.settings import read_repository_settings
from devops_tools.status_report import read_issue_headings_and_statuses

ISSUE_ID_PATTERN = r"(?:BE|GD)_S[0-9]{2}_[0-9]{2}_[a-z0-9]+(?:-[a-z0-9]+)*"
SETTINGS_TEXT = (
    "[tool.devops-tools]\n"
    'issues-directory = "docs/issues"\n'
    f"issue-id-pattern = '{ISSUE_ID_PATTERN}'\n"
    'closed-issues-directory = "closed"\n'
    "issue-status-lines = false\n"
    "story-id-pattern = 'S[0-9]{2}'\n"
    "story-closed-checklist = true\n"
)
ROADMAP_TEXT = "# Roadmap\n\n<!-- roadmap-order begin -->\n\n<!-- roadmap-order end -->\n"
STORY_TEXT = "# S01 First\n\n## S01 First story\n\n**Goal:** one goal.\n"


def write_open_issue(repository: Path, issue_id: str, extra_lines: str = "") -> Path:
    issue_file = repository / "docs" / "issues" / "open" / f"{issue_id}.md"
    issue_file.parent.mkdir(parents=True, exist_ok=True)
    issue_file.write_text(
        f"#### {issue_id} Title of {issue_id}\n{extra_lines}- Needs: —\n- Do: x\n",
        encoding="utf-8",
    )
    return issue_file


def build_repository(tmp_path: Path, settings_text: str = SETTINGS_TEXT) -> Path:
    (tmp_path / "pyproject.toml").write_text(settings_text, encoding="utf-8")
    stories_directory = tmp_path / "docs" / "stories"
    stories_directory.mkdir(parents=True)
    (stories_directory / "S01-first.md").write_text(STORY_TEXT, encoding="utf-8")
    (tmp_path / "docs" / "roadmap.md").write_text(ROADMAP_TEXT, encoding="utf-8")
    return tmp_path


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """
    A project whose issue directory is the status, with one story file and an empty roadmap.
    """
    return build_repository(tmp_path)


def run_close(repository: Path, branch: str, pull_request_number: str = "7") -> int:
    return CLOSE.main(
        [
            "--repository",
            str(repository),
            "--branch",
            branch,
            "--pull-request-number",
            pull_request_number,
            "--merge-date",
            "2026-01-02",
        ]
    )


def test_the_new_settings_are_read(tmp_path):
    """
    What: read_repository_settings.
    When: the table sets every story branch flow key.
    Then: each lands in its field, the flush count as a whole number.
    """
    build_repository(
        tmp_path,
        SETTINGS_TEXT + "flush-closed-issues-at = 10\nstory-branch-pattern = 'S[0-9]{2}-.+'\n",
    )
    settings = read_repository_settings(tmp_path)
    assert settings.closed_issues_directory == "closed"
    assert settings.issue_status_lines is False
    assert settings.story_id_pattern == "S[0-9]{2}"
    assert settings.story_closed_checklist is True
    assert settings.flush_closed_issues_at == 10
    assert settings.story_branch_pattern == "S[0-9]{2}-.+"


@pytest.mark.parametrize(
    ("extra_text", "message"),
    [
        ("flush-closed-issues-at = -1\n", "whole number"),
        ("flush-closed-issues-at = true\n", "whole number"),
        ("story-branch-pattern = '('\n", "not a regular expression"),
        ("story-id-pattern = '.*'\n", "matches empty text"),
    ],
)
def test_bad_story_branch_flow_settings_are_errors(tmp_path, extra_text, message):
    """
    What: read_repository_settings.
    When: a new key has a value of the wrong kind or a bad pattern.
    Then: reading fails and names the problem.
    """
    build_repository(tmp_path, SETTINGS_TEXT.replace("story-id-pattern = 'S[0-9]{2}'\n", ""))
    settings_file = tmp_path / "pyproject.toml"
    settings_file.write_text(settings_file.read_text() + extra_text, encoding="utf-8")
    with pytest.raises(RepositorySettingsError, match=message):
        read_repository_settings(tmp_path)


def test_a_flush_without_the_story_checklist_is_an_error(tmp_path):
    """
    What: read_repository_settings.
    When: flush-closed-issues-at is set and story-closed-checklist is not.
    Then: reading fails, because a flushed issue would be listed nowhere.
    """
    build_repository(
        tmp_path,
        '[tool.devops-tools]\nissues-directory = "docs/issues"\nflush-closed-issues-at = 3\n',
    )
    with pytest.raises(RepositorySettingsError, match="needs story-closed-checklist"):
        read_repository_settings(tmp_path)


@pytest.mark.parametrize("status_line", ["", "- Status: todo\n", "- Status: doing\n"])
def test_without_status_lines_a_merged_issue_always_closes(repository, status_line):
    """
    What: close-merged-issue with issue-status-lines = false.
    When: the merged branch names an open issue, with no status or a leftover one.
    Then: the issue moves to the closed directory without a Status line and with its Merged
    line after the heading.
    """
    open_file = write_open_issue(repository, "BE_S01_02_second-thing", status_line)
    assert run_close(repository, "BE_S01_02_second-thing") == 0
    assert not open_file.exists()
    closed_text = (repository / "docs/issues/closed/BE_S01_02_second-thing.md").read_text()
    assert closed_text.startswith(
        "#### BE_S01_02_second-thing Title of BE_S01_02_second-thing\n- Merged: #7, 2026-01-02\n"
    )
    assert "- Status:" not in closed_text


def test_closing_ticks_the_issue_in_its_story(repository):
    """
    What: close-merged-issue with story-closed-checklist.
    When: two issues of one story close one after the other.
    Then: the story file gets one Closed issues checklist with both, in closing order.
    """
    write_open_issue(repository, "GD_S01_01_first-thing")
    write_open_issue(repository, "BE_S01_02_second-thing")
    assert run_close(repository, "GD_S01_01_first-thing", "5") == 0
    assert run_close(repository, "BE_S01_02_second-thing", "6") == 0
    story_text = (repository / "docs/stories/S01-first.md").read_text()
    assert story_text == (
        STORY_TEXT + "\n**Closed issues:**\n\n"
        "- [x] `GD_S01_01_first-thing` Title of GD_S01_01_first-thing (#5, 2026-01-02)\n"
        "- [x] `BE_S01_02_second-thing` Title of BE_S01_02_second-thing (#6, 2026-01-02)\n"
    )


def test_a_tick_goes_into_an_existing_checklist_before_later_text(repository):
    """
    What: add_closed_checklist_line.
    When: the story already has a closed checklist followed by another paragraph.
    Then: the new line follows the last ticked line and the paragraph stays after it.
    """
    story_text = "## S01 x\n\n**Closed issues:**\n\n- [x] `A` a (#1, d)\n\n**Done when:** y\n"
    assert CLOSE.add_closed_checklist_line(story_text, "- [x] `B` b (#2, d)") == (
        "## S01 x\n\n**Closed issues:**\n\n- [x] `A` a (#1, d)\n- [x] `B` b (#2, d)\n\n"
        "**Done when:** y\n"
    )


def test_the_closed_directory_is_flushed_at_the_setting(tmp_path):
    """
    What: close-merged-issue with flush-closed-issues-at.
    When: the closing issue makes the closed directory reach the count, and one closed file is
    not ticked in any story.
    Then: every ticked closed file is deleted and the unticked one stays.
    """
    repository = build_repository(tmp_path, SETTINGS_TEXT + "flush-closed-issues-at = 3\n")
    closed_directory = repository / "docs/issues/closed"
    closed_directory.mkdir(parents=True)
    (closed_directory / "GD_S01_09_not-ticked.md").write_text("#### GD_S01_09_not-ticked x\n")
    write_open_issue(repository, "GD_S01_01_first-thing")
    write_open_issue(repository, "BE_S01_02_second-thing")
    assert run_close(repository, "GD_S01_01_first-thing", "5") == 0
    assert len(list(closed_directory.glob("*.md"))) == 2
    assert run_close(repository, "BE_S01_02_second-thing", "6") == 0
    assert sorted(path.name for path in closed_directory.glob("*.md")) == [
        "GD_S01_09_not-ticked.md"
    ]
    story_text = (repository / "docs/stories/S01-first.md").read_text()
    assert "`BE_S01_02_second-thing`" in story_text
    assert "`GD_S01_01_first-thing`" in story_text


def test_an_issue_of_a_missing_story_still_closes(repository, capsys):
    """
    What: close-merged-issue with story-closed-checklist.
    When: no story file has the issue's story heading.
    Then: the issue closes and the output says nothing was ticked.
    """
    write_open_issue(repository, "BE_S09_01_lost-story")
    assert run_close(repository, "BE_S09_01_lost-story") == 0
    assert (repository / "docs/issues/closed/BE_S09_01_lost-story.md").is_file()
    assert "nothing ticked" in capsys.readouterr().out


def test_a_ticked_issue_is_finished_for_the_roadmap(repository):
    """
    What: read_roadmap_issues_of_repository.
    When: an open issue needs an issue whose file was flushed and is only ticked in its story,
    and the directory is the status.
    Then: the ticked issue is done, the open issue is not blocked, and both belong to story S01.
    """
    story_file = repository / "docs/stories/S01-first.md"
    story_file.write_text(
        STORY_TEXT + "\n**Closed issues:**\n\n- [x] `GD_S01_01_first-thing` First (#5, d)\n"
    )
    write_open_issue(repository, "BE_S01_02_second-thing", "- Status: review\n")
    issue_file = repository / "docs/issues/open/BE_S01_02_second-thing.md"
    issue_file.write_text(
        issue_file.read_text().replace("- Needs: —", "- Needs: GD_S01_01_first-thing")
    )
    settings = read_repository_settings(repository)
    issues_by_id, story_ids = ORDER.read_roadmap_issues_of_repository(repository, settings)
    assert issues_by_id["GD_S01_01_first-thing"].status == "done"
    assert issues_by_id["BE_S01_02_second-thing"].status == "todo"
    assert issues_by_id["BE_S01_02_second-thing"].story_id == "S01"
    assert ORDER.list_unfinished_needs(issues_by_id["BE_S01_02_second-thing"], issues_by_id) == []
    assert story_ids == ["S01"]


def test_a_story_branch_needs_no_fragment(tmp_path):
    """
    What: check_changelog_fragments.
    When: the branch matches story-branch-pattern and has no issue ID.
    Then: no problem is reported; another branch without an issue ID still is.
    """
    (tmp_path / "changes").mkdir()
    settings = RepositorySettings(story_branch_pattern=r"S[0-9]{2}-.+")
    assert check_changelog_fragments(tmp_path, "S01-first-story", settings) == []
    assert check_changelog_fragments(tmp_path, "random-branch", settings) != []


def test_an_open_issue_file_without_a_status_line_reads_as_todo(tmp_path):
    """
    What: read_issue_headings_and_statuses.
    When: an open per-issue file has no Status line and the caller gives a default.
    Then: the issue reads as todo; without the default it is skipped as before.
    """
    issue_file = tmp_path / "BE_S01_02_second-thing.md"
    issue_file.write_text("#### BE_S01_02_second-thing Second\n- Needs: —\n")
    assert read_issue_headings_and_statuses(issue_file, "todo") == [
        ("BE_S01_02_second-thing", "Second", "todo")
    ]
    assert read_issue_headings_and_statuses(issue_file) == []
