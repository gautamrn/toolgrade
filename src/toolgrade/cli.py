"""Command-line entry point for ToolGrade."""

import argparse
import asyncio
import logging
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from mcp import StdioServerParameters

from toolgrade import __version__
from toolgrade.cases import CaseError, find_problems, load_cases
from toolgrade.connect import DEFAULT_TIMEOUT, ConnectError, Server, fetch_tools
from toolgrade.introspect import build_catalog, format_catalog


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


def list_tools(server: Server, timeout: float) -> int:
    tools = asyncio.run(fetch_tools(server, timeout))
    width = shutil.get_terminal_size().columns
    print(format_catalog(build_catalog(tools), width))
    return 0


def check_cases(path: Path, server: Server, timeout: float) -> int:
    cases = load_cases(path)
    problems = find_problems(cases, asyncio.run(fetch_tools(server, timeout)))
    for problem in problems:
        print(problem)
    print(f"{len(cases)} cases checked, {len(problems)} problems found")
    return 1 if problems else 0


def main(argv: Sequence[str] | None = None) -> int:
    # The MCP SDK logs a full traceback for each bad line a server prints.
    logging.getLogger("mcp").addHandler(logging.NullHandler())

    parser = build_parser()
    options = parser.parse_args(argv)
    if options.command is None:
        parser.print_help()
        return 0

    server: Server
    if options.server.startswith(("http://", "https://")):
        if options.args:
            parser.error("put options such as --timeout before the URL")
        server = options.server
    else:
        server = StdioServerParameters(command=options.server, args=options.args)

    try:
        if options.command == "check":
            return check_cases(options.cases, server, options.timeout)
        return list_tools(server, options.timeout)
    except (CaseError, ConnectError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
