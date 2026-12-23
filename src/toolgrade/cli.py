"""Command-line entry point for ToolGrade."""

import argparse
import asyncio
import logging
import shutil
import sys
from collections.abc import Sequence

from mcp import StdioServerParameters

from toolgrade import __version__
from toolgrade.connect import DEFAULT_TIMEOUT, ConnectError, fetch_tools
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
    list_parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help="seconds to wait for the server (default: %(default)g)",
    )
    list_parser.add_argument("program", help="program that starts the server")
    list_parser.add_argument(
        "args",
        nargs=argparse.REMAINDER,
        help="arguments passed to the program",
    )
    return parser


def list_tools(options: argparse.Namespace) -> int:
    server = StdioServerParameters(command=options.program, args=options.args)
    try:
        tools = asyncio.run(fetch_tools(server, options.timeout))
    except ConnectError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    width = shutil.get_terminal_size().columns
    print(format_catalog(build_catalog(tools), width))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    # The MCP SDK logs a full traceback for each bad line a server prints.
    logging.getLogger("mcp").addHandler(logging.NullHandler())

    parser = build_parser()
    options = parser.parse_args(argv)

    if options.command == "list":
        return list_tools(options)

    parser.print_help()
    return 0
