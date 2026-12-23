import sys
from pathlib import Path

from toolgrade.cli import main

DEMO_SERVER = Path(__file__).parent / "servers" / "demo.py"


def test_list_prints_tools_from_a_stdio_server(capsys):
    exit_code = main(["list", sys.executable, str(DEMO_SERVER)])

    assert exit_code == 0
    assert capsys.readouterr().out.splitlines() == ["add", "greet"]
