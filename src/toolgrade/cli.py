"""Command-line entry point for ToolGrade."""

import argparse
import asyncio
import logging
import shutil
import sys
from collections.abc import Sequence
from contextlib import nullcontext
from pathlib import Path

from dotenv import load_dotenv
from mcp import StdioServerParameters, Tool

from toolgrade.batch import Budget, BudgetError, Job, plan_jobs, run_batch
from toolgrade.calibrate import format_calibration, pair_labels
from toolgrade.cases import Case, CaseError, find_problems, load_cases, save_cases
from toolgrade.connect import ConnectError, Server, fetch_tools
from toolgrade.generate import GenerateError, generate_cases, openai_case_writer
from toolgrade.grades import ScoreError, format_scores, load_traces
from toolgrade.introspect import build_catalog, format_catalog, is_deprecated
from toolgrade.judge import judge_runs, openai_judge
from toolgrade.labels import label_runs, load_labels
from toolgrade.models import Model, ModelError, openai_model
from toolgrade.options import build_parser
from toolgrade.plans import plan_cases
from toolgrade.review import review_hints
from toolgrade.run import run_request
from toolgrade.sandbox import SandboxError, describe_files
from toolgrade.trace import Run, TraceError, format_cost, new_trace_folder, save_trace

# Problems to report in one line instead of a traceback.
ERRORS = (
    BudgetError,
    CaseError,
    ConnectError,
    GenerateError,
    ModelError,
    SandboxError,
    ScoreError,
    TraceError,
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


def run_cases(options: argparse.Namespace, server: Server) -> int:
    jobs = plan_jobs(load_cases(options.cases), options.case, options.repeat)
    budget = Budget(options.max_cost, options.model)
    load_dotenv(".env")
    openai_model(options.model, [])  # Fails now if there's no API key.
    traces = new_trace_folder(options.traces)

    def start_model(tools: Sequence[Tool]) -> Model:
        return budget.guard(openai_model(options.model, tools))

    def save(job: Job, run: Run) -> Path:
        return save_trace(
            run, job.case, job.number, job.repeat, options.model, traces
        )

    # With many runs, the server's messages would bury the results.
    path = traces / "server.log"
    with path.open("w", encoding="utf-8") if len(jobs) > 1 else nullcontext() as log:

        def attempt(job: Job, run: Run) -> None:
            # Only the request is passed on, so the model can't see the answer key.
            request = job.case.intent
            asyncio.run(
                run_request(
                    request,
                    server,
                    options.files,
                    start_model,
                    options.timeout,
                    run,
                    log,
                )
            )

        return 1 if run_batch(jobs, attempt, save) else 0


def score_runs(options: argparse.Namespace) -> int:
    traces = load_traces(options.traces)
    grounded = None
    if options.judge:
        model = options.judge_model
        budget = Budget(options.max_cost, model)
        load_dotenv(".env")
        judge = openai_judge(model)
        if model in {trace["model"] for trace in traces}:
            print(f"warning: {model} is judging its own runs, so it may miss its own")
            print("mistakes; choose another with --judge-model\n")
        verdicts = judge_runs(traces, options.traces, judge, model, budget)
        grounded = {name: verdict.grounded for name, verdict in verdicts.items()}
        if budget.spent:
            print(f"Judge cost: {format_cost(budget.spent)}\n")
    print(format_scores(traces, grounded))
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
    try:
        if options.command == "score":
            return score_runs(options)
        if options.command == "label":
            label_runs(options.traces, options.out)
            return 0
        if options.command == "calibrate":
            model = options.judge_model
            pairs, unjudged = pair_labels(load_labels(options.labels), model)
            print(format_calibration(pairs, unjudged, model))
            return 0

        server: Server
        if options.server.startswith(("http://", "https://")):
            if options.args:
                parser.error("put options such as --timeout before the URL")
            server = options.server
        else:
            server = StdioServerParameters(command=options.server, args=options.args)

        if options.command == "check":
            return check_cases(options.cases, server, options.timeout)
        if options.command == "generate":
            return write_cases(
                options.out, options.model, options.files, server, options.timeout
            )
        if options.command == "run":
            return run_cases(options, server)
        return list_tools(server, options.timeout)
    except ERRORS as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
