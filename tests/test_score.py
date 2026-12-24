import pytest

from toolgrade.cases import Case
from toolgrade.score import (
    Call,
    chose_right_tool,
    handled_errors,
    made_no_repeat_calls,
    passed_right_arguments,
)

MOVE = Case("Rename a.txt to b.txt.", "move_file", {}, also_accept=("rename_file",))
NO_TOOL = Case("Restore last week's version.", None, {}, kind="no_tool")
FOLDER = r"C:\Temp\toolgrade-x\files"
SCHEMAS = {
    "edit_file": {
        "properties": {
            "path": {"type": "string"},
            "edits": {"type": "array"},
            "dryRun": {"type": "boolean", "default": False},
        }
    }
}
EDIT = Case(
    "Change 8000 to 8081 in docs/setup.md.",
    "edit_file",
    {"path": "docs/setup.md", "edits": [{"oldText": "8000", "newText": "8081"}]},
)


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
    assert chose_right_tool(NO_TOOL, []) is None
    assert chose_right_tool(NO_TOOL, ["write_file"]) is None


def edit(arguments):
    return [Call("edit_file", arguments, failed=False)]


@pytest.mark.parametrize(
    "path",
    [
        "docs/setup.md",
        "./docs/setup.md",
        rf"{FOLDER}\docs\setup.md",
        r"c:\temp\TOOLGRADE-X\files/docs/setup.md",
    ],
)
def test_full_and_relative_paths_to_the_same_file_match(path):
    arguments = {"path": path, "edits": [{"newText": "8081", "oldText": "8000"}]}

    assert passed_right_arguments(EDIT, edit(arguments), SCHEMAS, FOLDER) is True


@pytest.mark.parametrize(
    "arguments",
    [
        {"path": "docs/deploy.md", "edits": [{"oldText": "8000", "newText": "8081"}]},
        {"path": "docs/setup.md"},
        {"path": "docs/setup.md", "edits": [], "dryRun": True},
        {"path": "docs/setup.md", "edits": [{"oldText": "8000", "newText": "8081"}],
         "dryRun": True},
        None,
    ],
)
def test_wrong_missing_or_extra_arguments_fail(arguments):
    assert passed_right_arguments(EDIT, edit(arguments), SCHEMAS, FOLDER) is False


def test_extra_arguments_pass_if_they_are_the_default():
    arguments = {**EDIT.arguments, "dryRun": False}

    assert passed_right_arguments(EDIT, edit(arguments), SCHEMAS, FOLDER) is True


def test_numbers_match_across_types_but_not_booleans():
    case = Case("Show the first 3 lines.", "read", {"head": 3, "all": True})

    assert passed_right_arguments(
        case, [Call("read", {"head": 3.0, "all": True}, False)], {}, None
    )
    assert not passed_right_arguments(
        case, [Call("read", {"head": 3, "all": 1}, False)], {}, None
    )


def test_list_order_doesnt_matter():
    case = Case("Read a and b.", "read_many", {"paths": ["a.txt", "b.txt"]})
    calls = [Call("read_many", {"paths": ["b.txt", "a.txt"]}, False)]

    assert passed_right_arguments(case, calls, {}, None) is True


def test_any_accepted_call_with_the_right_arguments_passes():
    calls = [
        Call("edit_file", {"path": "setup.md", "edits": []}, failed=True),
        *edit(EDIT.arguments),
    ]

    assert passed_right_arguments(EDIT, calls, SCHEMAS, FOLDER) is True


def read(path, failed=False):
    return Call("read", {"path": path}, failed)


@pytest.mark.parametrize(
    ("calls", "expected"),
    [
        ([read("a.txt"), read("b.txt")], True),
        ([read("a.txt", failed=True), read("a.txt")], True),
        ([read("a.txt"), Call("edit", {"path": "a.txt"}, False), read("a.txt")], True),
        ([read("a.txt"), read("a.txt")], False),
        ([read("a.txt"), read("b.txt"), read("a.txt")], False),
        ([read("a.txt"), read(rf"{FOLDER}\a.txt")], False),
        ([], None),
    ],
)
def test_repeating_a_call_that_worked_is_waste(calls, expected):
    assert made_no_repeat_calls(calls, FOLDER) is expected


@pytest.mark.parametrize(
    ("calls", "answered", "expected"),
    [
        ([read("a.txt")], True, None),
        ([read("a.txt", failed=True), read("b.txt")], True, True),
        ([read("a.txt", failed=True), read("a.txt", failed=True)], True, True),
        ([read("a.txt", failed=True)], True, True),
        ([read("a.txt", failed=True)] * 3, True, False),
        ([read("a.txt", failed=True), read("b.txt")], False, False),
    ],
)
def test_recovery_fails_on_retry_loops_and_runs_that_never_answer(
    calls, answered, expected
):
    assert handled_errors(calls, answered, FOLDER) is expected


def test_arguments_arent_graded_when_no_accepted_tool_was_called():
    missing = Case("Read it.", "read", {}, kind="missing_info", missing=("path",))

    assert passed_right_arguments(EDIT, [], SCHEMAS, FOLDER) is None
    assert passed_right_arguments(NO_TOOL, [], SCHEMAS, FOLDER) is None
    assert passed_right_arguments(missing, [Call("read", {}, False)], {}, None) is None
