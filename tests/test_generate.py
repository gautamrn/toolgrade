import sys
from pathlib import Path

import pytest
from mcp import Tool

from toolgrade.cases import Case, CaseError, load_cases, save_cases
from toolgrade.cli import main
from toolgrade.generate import generate_cases
from toolgrade.plans import CasePlan

DEMO_SERVER = Path(__file__).parent / "servers" / "demo.py"

GREET = Tool(
    name="greet",
    input_schema={
        "type": "object",
        "properties": {"name": {"type": "string"}, "times": {"type": "integer"}},
        "required": ["name"],
    },
)
PING = Tool(name="ping", input_schema={"type": "object"})


@pytest.fixture(autouse=True)
def no_real_api_calls(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("tests must not call OpenAI")

    monkeypatch.setattr("toolgrade.generate.OpenAI", fail)


def test_generate_keeps_valid_cases_and_explains_skipped_ones():
    def write_case(plan, tools):
        if plan.tool.name == "ping":
            raise CaseError("the model didn't write a case")
        return Case("Say hello to Priya.", "greet", {"name": "Priya"})

    plans = [CasePlan(GREET), CasePlan(PING)]
    cases, skipped = generate_cases(plans, [GREET, PING], write_case)

    assert cases == [Case("Say hello to Priya.", "greet", {"name": "Priya"})]
    assert skipped == ["ping (normal): the model didn't write a case"]


@pytest.mark.parametrize(
    ("plan", "case", "reason"),
    [
        pytest.param(
            CasePlan(GREET),
            Case("Say hello to Priya.", "greet", {"username": "Priya"}),
            "greet (normal): unknown argument 'username'; "
            "'name' is a required property",
            id="wrong-argument",
        ),
        pytest.param(
            CasePlan(GREET, "boundary", "times", 3),
            Case("Greet Priya twice.", "greet", {"name": "Priya", "times": 2}),
            "greet (boundary): 'times' should be 3",
            id="missed-boundary",
        ),
        pytest.param(
            CasePlan(GREET, "missing_info", "name"),
            Case(
                "Greet Priya.",
                "greet",
                {"name": "Priya"},
                kind="missing_info",
                missing=("name",),
            ),
            "greet (missing_info): 'name' is marked missing but has a value",
            id="nothing-missing",
        ),
    ],
)
def test_generate_skips_cases_that_miss_their_goal(plan, case, reason):
    cases, skipped = generate_cases([plan], [GREET], lambda plan, tools: case)

    assert cases == []
    assert skipped == [reason]


def test_generate_never_accepts_a_deprecated_tool():
    old = Tool(
        name="old_greet",
        description="DEPRECATED: Use greet instead.",
        input_schema=GREET.input_schema,
    )
    wave = Tool(name="wave", input_schema=GREET.input_schema)

    def write_case(plan, tools):
        return Case("Greet Priya.", "greet", {"name": "Priya"}, ("old_greet", "wave"))

    [case], _ = generate_cases([CasePlan(GREET)], [GREET, old, wave], write_case)

    assert case.also_accept == ("wave",)


def test_saved_cases_load_back_unchanged(tmp_path):
    path = tmp_path / "cases.yaml"
    cases = [
        Case("Say hello to Zoë.", "greet", {"name": "Zoë"}),
        Case("Say hello.", "greet", {}, kind="missing_info", missing=("name",)),
        Case("Forget that I exist.", None, {}, kind="no_tool"),
    ]

    save_cases(cases, path)

    assert load_cases(path) == cases


def test_generate_command_saves_every_kind_of_case(tmp_path, monkeypatch, capsys):
    def write_case(plan, tools):
        if plan.tool is None:
            return Case("Hi", None, {}, kind=plan.kind)
        arguments = {"a": 5, "b": 4} if plan.tool.name == "add" else {"name": "Priya"}
        missing = ()
        if plan.kind == "missing_info":
            del arguments[plan.argument]
            missing = (plan.argument,)
        return Case("Hi", plan.tool.name, arguments, kind=plan.kind, missing=missing)

    seen_files = []

    def fake_writer(model, files):
        seen_files.append(files)
        return write_case

    monkeypatch.setattr("toolgrade.cli.openai_case_writer", fake_writer)
    path = tmp_path / "cases.yaml"
    folder = tmp_path / "files"
    folder.mkdir()
    (folder / "todo.txt").write_text("buy milk", encoding="utf-8")

    options = ["--out", str(path), "--files", str(folder)]
    exit_code = main(["generate", *options, sys.executable, str(DEMO_SERVER)])

    output = capsys.readouterr().out
    assert exit_code == 0
    assert seen_files == ["File todo.txt:\nbuy milk"]
    assert "Writing 6 cases" in output
    assert "review case 1: the request never says a = 5" in output
    assert "6 cases saved" in output
    kinds = [case.kind for case in load_cases(path)]
    assert kinds == ["normal", "missing_info"] * 2 + ["no_tool"] * 2


def test_generate_command_never_overwrites_a_file(tmp_path, capsys):
    path = tmp_path / "cases.yaml"
    path.write_text("my edits", encoding="utf-8")

    exit_code = main(["generate", "--out", str(path), sys.executable, str(DEMO_SERVER)])

    assert exit_code == 1
    assert "already exists" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == "my edits"


def test_generate_command_needs_an_api_key(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    exit_code = main(["generate", "--out", "new.yaml", sys.executable, str(DEMO_SERVER)])

    assert exit_code == 1
    assert "OPENAI_API_KEY is not set" in capsys.readouterr().err
