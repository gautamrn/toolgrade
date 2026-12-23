import sys
from pathlib import Path

import pytest

from toolgrade.cli import main

DEMO_SERVER = Path(__file__).parent / "servers" / "demo.py"


def test_list_prints_tools_from_a_stdio_server(capsys):
    exit_code = main(["list", sys.executable, str(DEMO_SERVER)])

    assert exit_code == 0
    header, add, greet = capsys.readouterr().out.splitlines()
    assert header.split() == ["TOOL", "REQUIRED", "ARGS", "DESCRIPTION"]
    assert add.split(maxsplit=3) == ["add", "a,", "b", "Add two numbers."]
    assert greet.split(maxsplit=2) == ["greet", "name", "Greet someone by name."]


@pytest.mark.parametrize(
    ("command", "message"),
    [
        pytest.param(["no-such-program"], "could not start", id="missing"),
        pytest.param(
            [sys.executable, "-c", "raise SystemExit(3)"],
            "Connection closed",
            id="exits",
        ),
        pytest.param(
            [sys.executable, "-c", "print('not json')"],
            "Connection closed",
            id="not-mcp",
        ),
        pytest.param(
            ["--timeout", "1", sys.executable, "-c", "import time; time.sleep(60)"],
            "did not respond within 1s",
            id="hangs",
        ),
    ],
)
def test_list_reports_a_broken_server_in_one_line(command, message, capsys):
    exit_code = main(["list", *command])

    output = capsys.readouterr()
    assert exit_code == 1
    assert output.out == ""
    assert output.err.startswith("error: ")
    assert message in output.err
    assert len(output.err.splitlines()) == 1
