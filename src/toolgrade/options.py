"""Define ToolGrade's commands and their options."""

import argparse
from pathlib import Path

from toolgrade import __version__
from toolgrade.connect import DEFAULT_TIMEOUT
from toolgrade.generate import DEFAULT_MODEL
from toolgrade.judge import DEFAULT_JUDGE_MODEL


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

    run_parser = commands.add_parser("run", help="let a model attempt the test cases")
    run_parser.add_argument(
        "--case", type=int, help="attempt only this case, counting from 1"
    )
    run_parser.add_argument(
        "--repeat",
        type=_whole_number,
        default=1,
        metavar="TIMES",
        help="attempts at each case, since models vary (default: %(default)s)",
    )
    run_parser.add_argument(
        "--max-cost",
        type=_dollars,
        default=0.25,
        metavar="DOLLARS",
        help="stop once this much is spent, or inf for no limit (default: %(default)s)",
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
        help="where to save a recording of each run (default: %(default)s)",
    )
    run_parser.add_argument("cases", type=Path, help="YAML file of test cases")
    _add_server_arguments(run_parser)

    score_parser = commands.add_parser("score", help="grade the runs in a trace folder")
    score_parser.add_argument(
        "--judge",
        action="store_true",
        help="ask a model whether each answer is backed by the tool results",
    )
    score_parser.add_argument(
        "--judge-model",
        default=DEFAULT_JUDGE_MODEL,
        help="OpenAI model that judges (default: %(default)s)",
    )
    score_parser.add_argument(
        "--max-cost",
        type=_dollars,
        default=0.25,
        metavar="DOLLARS",
        help="stop judging once this much is spent (default: %(default)s)",
    )
    score_parser.add_argument(
        "traces", type=Path, help="folder of traces from one run command"
    )

    label_parser = commands.add_parser(
        "label", help="say yourself whether answers are backed, to check the judge"
    )
    label_parser.add_argument(
        "--out", type=Path, required=True, help="YAML file to add your labels to"
    )
    label_parser.add_argument(
        "traces", type=Path, help="folder of traces from one run command"
    )

    calibrate_parser = commands.add_parser(
        "calibrate", help="measure how often the judge agrees with your labels"
    )
    calibrate_parser.add_argument(
        "--judge-model",
        default=DEFAULT_JUDGE_MODEL,
        help="OpenAI model whose verdicts to check (default: %(default)s)",
    )
    calibrate_parser.add_argument("labels", type=Path, help="YAML file of labels")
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


def _whole_number(text: str) -> int:
    if not text.isdecimal() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"'{text}' must be a whole number from 1 up")
    return int(text)


def _dollars(text: str) -> float:
    try:
        amount = float(text)
    except ValueError:
        amount = 0
    # Written this way round to reject "nan" too, which would never stop a run.
    if not amount > 0:
        raise argparse.ArgumentTypeError(f"'{text}' must be an amount above 0")
    return amount
