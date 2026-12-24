import pytest

from toolgrade.cases import Case
from toolgrade.review import review_hints


def test_values_the_user_stated_need_no_review():
    case = Case(
        "Preview replacing `timeout = 30`\nwith 'timeout = 45' in Config.ini, top 5.",
        "edit_file",
        {
            "path": "config.ini",
            "edits": [{"oldText": "timeout = 30", "newText": "timeout = 45"}],
            "limit": 5.0,
            "dryRun": True,
        },
    )

    assert review_hints([case]) == []


@pytest.mark.parametrize(
    ("intent", "arguments", "hint"),
    [
        ("What is 5 plus 4?", {"a": 50, "b": 4}, "a = 50"),
        ("What is 50 plus 4?", {"a": 5, "b": 4}, "a = 5"),
        ("What is 5.5 plus 4?", {"a": 5, "b": 4}, "a = 5"),
        (
            "Change timeout=30.",
            {"edits": [{"oldText": "timeout=30\nretries=3"}]},
            "edits[0].oldText = 'timeout=30\\nretries=3'",
        ),
    ],
)
def test_values_the_user_never_stated_are_flagged(intent, arguments, hint):
    case = Case(intent, "add", arguments)

    assert review_hints([case]) == [f"case 1: the request never says {hint}"]


def test_no_tool_cases_always_need_a_look():
    case = Case("Delete old.txt.", None, {}, kind="no_tool")

    assert review_hints([case]) == [
        "case 1: make sure that no tool, or mix of tools, can do this"
    ]


def test_only_unmistakable_tool_names_are_flagged():
    cases = [
        Case("Please add these up.", "add", {}),
        Case("Use read_file on my notes.", "read_file", {}),
    ]

    assert review_hints(cases) == ["case 2: the request names the tool 'read_file'"]


def test_instructions_posing_as_requests_are_flagged():
    cases = [
        Case("Ask for a listing without saying which folder.", "list", {}),
        Case("Could you ask Leo for the notes?", "ask", {}),
    ]

    assert review_hints(cases) == [
        "case 1: the request sounds like instructions, not something a user would say"
    ]
