"""Command-line entry point for ToolGrade."""

import argparse
import asyncio
from collections.abc import Sequence

from mcp import StdioServerParameters

from toolgrade import __version__
from toolgrade.connect import fetch_tools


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
    list_parser.add_argument("program", help="program that starts the server")
    list_parser.add_argument(
        "args",
        nargs=argparse.REMAINDER,
        help="arguments passed to the program",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    options = parser.parse_args(argv)

    if options.command == "list":
        server = StdioServerParameters(command=options.program, args=options.args)
        for tool in asyncio.run(fetch_tools(server)):
            print(tool.name)
        return 0

    parser.print_help()
    return 0
