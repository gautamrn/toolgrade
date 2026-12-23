import sys
from pathlib import Path

import pytest
from mcp import Tool

from toolgrade.cases import Case, CaseError, find_problems, load_cases, save_cases
from toolgrade.cli import main

TESTS = Path(__file__).parent
DEMO_CASES = TESTS / "cases" / "demo.yaml"
DEMO_SERVER = TESTS / "servers" / "demo.py"

ADD = Tool(
    name="add",
    input_schema={
        "type": "object",
        "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
        "required": ["a", "b"],
    },
)


def test_load_cases_reads_every_field():
    assert load_cases(DEMO_CASES) == [
        Case("Say hello to G4.", "greet", {"name": "G4"}),
        Case("What is 5 plus 4?", "add", {"a": 5, "b": 4}),
    ]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "must contain a list"),
        ("- just text", "case 1: must be a set of fields"),
        ("- intent: Hi\n  tool: greet", "case 1: unknown field 'tool'"),
        ("- intent: Hi", "case 1: 'expected_tool' must be text"),
        ("- {intent: Hi, expected_tool: greet, arguments: 5}", "'arguments' must be"),
        ("- {intent: Hi, expected_tool: greet, also_accept: wave}", "'also_accept'"),
        ("- {intent: Hi, expected_tool: greet, kind: hard}", "'kind' must be one of"),
        ("- {intent: Hi, expected_tool: greet, kind: missing_info}", "'missing' must"),
        ("- {intent: Hi, expected_tool: greet, missing: [name]}", "'missing' must"),
        ("- {intent: Hi, kind: no_tool, expected_tool: greet}", "no_tool case can't"),
        ("- intent: [", "not valid YAML"),
    ],
)
def test_load_cases_rejects_malformed_files(tmp_path, text, message):
    path = tmp_path / "cases.yaml"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(CaseError, match=message):
        load_cases(path)


def test_problems_name_wrong_and_missing_arguments():
    case = Case("add 2 numbers.", "add", {"name": "5,4"})

    assert find_problems([case], [ADD]) == [
        "case 1: unknown argument 'name'",
        "case 1: 'a' is a required property",
        "case 1: 'b' is a required property",
    ]


def test_problems_name_wrong_types_and_unknown_tools():
    cases = [
        Case("What is five plus 4?", "add", {"a": "five", "b": 4}),
        Case("What is 5 minus 4?", "subtract", {"a": 5, "b": 4}),
    ]

    assert find_problems(cases, [ADD]) == [
        "case 1: a: 'five' is not of type 'integer'",
        "case 2: the server has no tool named 'subtract'",
    ]


def test_also_accept_loads_and_saves(tmp_path):
    path = tmp_path / "cases.yaml"
    case = Case("What is 5 plus 4?", "add", {"a": 5, "b": 4}, ("sum",))

    save_cases([case], path)

    assert "also_accept:\n  - sum" in path.read_text(encoding="utf-8")
    assert load_cases(path) == [case]


def test_problems_cover_every_accepted_tool():
    total = Tool(name="total", input_schema={"properties": {"numbers": {}}})
    case = Case("What is 5 plus 4?", "add", {"a": 5, "b": 4}, ("total", "sum"))

    assert find_problems([case], [ADD, total]) == [
        "case 1: also_accept 'total': unknown argument 'a'",
        "case 1: also_accept 'total': unknown argument 'b'",
        "case 1: the server has no tool named 'sum'",
    ]


def test_missing_info_cases_must_leave_out_only_what_is_marked_missing():
    def ask(arguments, *missing):
        return Case("Hi", "add", arguments, kind="missing_info", missing=missing)

    cases = [ask({"b": 4}, "a"), ask({}, "a"), ask({"a": 5, "b": 4}, "a", "c")]

    assert find_problems(cases, [ADD]) == [
        "case 2: 'b' is a required property",
        "case 3: 'a' is marked missing but has a value",
        "case 3: 'c' is marked missing but isn't required",
    ]


def test_check_command_passes_good_cases(capsys):
    exit_code = main(["check", str(DEMO_CASES), sys.executable, str(DEMO_SERVER)])

    assert exit_code == 0
    assert capsys.readouterr().out == "2 cases checked, 0 problems found\n"


def test_check_command_fails_bad_cases(tmp_path, capsys):
    path = tmp_path / "cases.yaml"
    path.write_text("- {intent: Hi, expected_tool: wave}", encoding="utf-8")

    exit_code = main(["check", str(path), sys.executable, str(DEMO_SERVER)])

    assert exit_code == 1
    assert "no tool named 'wave'" in capsys.readouterr().out
