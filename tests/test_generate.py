import sys
from pathlib import Path

import pytest
from mcp import Tool

from toolgrade.cases import Case, CaseError, load_cases, save_cases
from toolgrade.cli import main
from toolgrade.generate import generate_cases

DEMO_SERVER = Path(__file__).parent / "servers" / "demo.py"

GREET = Tool(
    name="greet",
    input_schema={
        "type": "object",
        "properties": {"name": {"type": "string"}},
        "required": ["name"],
    },
)
PING = Tool(name="ping", input_schema={"type": "object"})


def test_generate_keeps_valid_cases_and_explains_skipped_ones():
    def write_case(tool, tools):
        if tool.name == "ping":
            raise CaseError("the model didn't write a case")
        return Case("Say hello to Priya.", tool.name, {"name": "Priya"})

    cases, skipped = generate_cases([GREET, PING], write_case)

    assert cases == [Case("Say hello to Priya.", "greet", {"name": "Priya"})]
    assert skipped == ["ping: the model didn't write a case"]


def test_generate_skips_cases_that_break_the_schema():
    def write_case(tool, tools):
        return Case("Say hello to Priya.", tool.name, {"username": "Priya"})

    cases, skipped = generate_cases([GREET], write_case)

    assert cases == []
    assert skipped == [
        "greet: unknown argument 'username'; 'name' is a required property"
    ]


def test_saved_cases_load_back_unchanged(tmp_path):
    path = tmp_path / "cases.yaml"
    cases = [Case("Say hello to Zoë.", "greet", {"name": "Zoë"}), Case("Hi", "ping", {})]

    save_cases(cases, path)

    assert load_cases(path) == cases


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


@pytest.fixture(autouse=True)
def no_real_api_calls(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("tests must not call OpenAI")

    monkeypatch.setattr("toolgrade.generate.OpenAI", fail)
