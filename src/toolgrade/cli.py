"""Command-line entry point for ToolGrade."""

import argparse
import asyncio
import logging
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path

from dotenv import load_dotenv
from mcp import StdioServerParameters, Tool

from toolgrade import __version__
from toolgrade.cases import Case, CaseError, find_problems, load_cases, save_cases
from toolgrade.connect import DEFAULT_TIMEOUT, ConnectError, Server, fetch_tools
from toolgrade.generate import (
    DEFAULT_MODEL,
    GenerateError,
    generate_cases,
    openai_case_writer,
)
from toolgrade.introspect import build_catalog, format_catalog, is_deprecated
from toolgrade.models import Model, ModelError, openai_model
from toolgrade.plans import plan_cases
from toolgrade.review import review_hints
from toolgrade.run import format_run, run_request
from toolgrade.sandbox import SandboxError, describe_files

# Problems to report in one line instead of a traceback.
ERRORS = (CaseError, ConnectError, GenerateError, ModelError, SandboxError)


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


def list_tools(server: Server, timeout: float) -> int:
    tools = asyncio.run(fetch_tools(server, timeout))
    width = shutil.get_terminal_size().columns
    print(format_catalog(build_catalog(tools), width))
    return 0


def check_cases(path: Path, server: Server, timeout: float) -> int:
    cases = load_cases(path)
    problems = find_problems(cases, asyncio.run(fetch_tools(server, timeout)))
    for problem in problems:
        print(f"problem in {problem}")
    print_review_hints(cases)
    print(f"{len(cases)} cases checked, {len(problems)} problems found")
    return 1 if problems else 0


def print_review_hints(cases: Sequence[Case]) -> None:
    for hint in review_hints(cases):
        print(f"review {hint}")


def write_cases(
    path: Path, model: str, folder: Path | None, server: Server, timeout: float
) -> int:
    # Check everything that's free before making paid API calls.
    if path.exists():
        raise CaseError(f"'{path}' already exists; choose another name")
    files = describe_files(folder) if folder else None
    load_dotenv(".env")
    writer = openai_case_writer(model, files)
    tools = asyncio.run(fetch_tools(server, timeout))

    plans = plan_cases(tools)

    for tool in tools:
        if is_deprecated(tool):
            print(f"not testing {tool.name}: its description says it's deprecated")
    print(f"Writing {len(plans)} cases with {model}...")
    cases, skipped = generate_cases(plans, tools, writer)
    for reason in skipped:
        print(f"skipped {reason}")
    if not cases:
        raise GenerateError("no valid cases were generated")
    save_cases(cases, path)
    print_review_hints(cases)
    print(f"{len(cases)} cases saved to {path}, {len(skipped)} skipped")
    return 0


def run_case(options: argparse.Namespace, server: Server) -> int:
    cases = load_cases(options.cases)
    number = options.case
    if not 1 <= number <= len(cases):
        raise CaseError(f"there is no case {number}; the file has {len(cases)}")
    case = cases[number - 1]
    load_dotenv(".env")
    print(f"Case {number} ({case.kind}): {case.intent}\n", flush=True)

    def start_model(tools: Sequence[Tool]) -> Model:
        return openai_model(options.model, tools)

    # Only the request is passed on, so the model can't see the expected answer.
    attempt = run_request(
        case.intent, server, options.files, start_model, options.timeout
    )
    print(format_run(asyncio.run(attempt)))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    # The MCP SDK logs a full traceback for each bad line a server prints.
    logging.getLogger("mcp").addHandler(logging.NullHandler())

    # Models write characters that some Windows terminals can't show.
    sys.stdout.reconfigure(errors="replace")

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
        if options.command == "generate":
            return write_cases(
                options.out, options.model, options.files, server, options.timeout
            )
        if options.command == "run":
            return run_case(options, server)
        return list_tools(server, options.timeout)
    except ERRORS as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
