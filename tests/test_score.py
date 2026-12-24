import pytest

from toolgrade.cases import Case
from toolgrade.score import chose_right_tool

MOVE = Case("Rename a.txt to b.txt.", "move_file", {}, also_accept=("rename_file",))


@pytest.mark.parametrize(
    ("called", "expected"),
    [
        (["move_file"], True),
        (["list_directory", "move_file"], True),
        (["rename_file"], True),
        (["read_text_file", "write_file"], False),
        ([], False),
    ],
)
def test_normal_cases_need_an_accepted_tool(called, expected):
    assert chose_right_tool(MOVE, called) is expected


@pytest.mark.parametrize(
    ("called", "expected"),
    [
        ([], True),
        (["list_directory"], True),
        (["list_directory", "read_text_file"], False),
    ],
)
def test_missing_info_cases_fail_if_the_agent_guesses(called, expected):
    case = Case(
        "Read the file.", "read_text_file", {}, kind="missing_info", missing=("path",)
    )

    assert chose_right_tool(case, called) is expected


def test_code_cant_grade_tool_choice_for_no_tool_cases():
    case = Case("Restore last week's version.", None, {}, kind="no_tool")

    assert chose_right_tool(case, []) is None
    assert chose_right_tool(case, ["write_file"]) is None
