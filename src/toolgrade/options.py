"""Define ToolGrade's commands and their options."""

import argparse
from pathlib import Path

from toolgrade import __version__
from toolgrade.connect import DEFAULT_TIMEOUT
from toolgrade.generate import DEFAULT_MODEL


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="toolgrade",
        description="Grade how well AI agents can use your MCP server.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    commands = parser.add_subparsers(dest="command")

    list_parser = commands.add_parser("list", help="list a server's tools")
    _add_server_arguments(list_parser)

    check_parser = commands.add_parser(
        "check", help="check a case file against a server's schemas"
    )
    check_parser.add_argument("cases", type=Path, help="YAML file of test cases")
    _add_server_arguments(check_parser)

    generate_parser = commands.add_parser(
        "generate", help="write test cases for a server's tools"
    )
    generate_parser.add_argument(
        "--out", type=Path, required=True, help="new YAML file to write"
    )
    generate_parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help="OpenAI model that writes the cases (default: %(default)s)",
    )
    generate_parser.add_argument(
        "--files",
        type=Path,
        metavar="FOLDER",
        help="folder the cases should be about; its contents are sent to OpenAI",
    )
    _add_server_arguments(generate_parser)

    run_parser = commands.add_parser("run", help="let a model attempt a test case")
    run_parser.add_argument(
        "--case", type=int, required=True, help="number of the case, starting at 1"
    )
    run_parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help="OpenAI model to test (default: %(default)s)",
    )
    run_parser.add_argument(
        "--files",
        type=Path,
        metavar="FOLDER",
        help="start the server in a temporary copy of this folder",
    )
    run_parser.add_argument(
        "--traces",
        type=Path,
        default=Path("traces"),
        metavar="FOLDER",
        help="where to save a recording of the run (default: %(default)s)",
    )
    run_parser.add_argument("cases", type=Path, help="YAML file of test cases")
    _add_server_arguments(run_parser)
    return parser


def _add_server_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="seconds to wait for the server (default: %(default)g)",
    )
    parser.add_argument(
        "server", help="URL of the server, or the program that starts it"
    )
    parser.add_argument(
        "args",
        nargs=argparse.REMAINDER,
        help="arguments passed to the program",
    )
