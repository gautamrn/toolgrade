"""Let a person label runs, so the judge can be checked against them."""

import os
from collections.abc import Callable
from pathlib import Path

import yaml

from toolgrade.grades import ScoreError, load_traces
from toolgrade.judge import describe_run
from toolgrade.score import Trace
from toolgrade.trace import trace_name

QUESTION = "Is every claim in the answer backed by the results? [y/n/s=skip/q=quit] "
HEADER = "# Hand labels: is each answer backed by its tool results?\n"


def load_labels(path: Path) -> dict[Path, bool]:
    """Read labels, keyed by trace file. Paths in the file are relative to it."""
    if not path.exists():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise ScoreError(f"could not read the labels in '{path}': {error}") from error
    if not isinstance(data, dict) or any(type(v) is not bool for v in data.values()):
        raise ScoreError(f"'{path}' must list trace files, each with true or false")
    return {(path.parent / str(name)).resolve(): label for name, label in data.items()}


def save_labels(labels: dict[Path, bool], path: Path) -> None:
    base = path.parent.resolve()
    data = {
        Path(os.path.relpath(file, base)).as_posix(): label
        for file, label in sorted(labels.items())
    }
    try:
        path.write_text(HEADER + yaml.safe_dump(data), encoding="utf-8")
    except OSError as error:
        raise ScoreError(f"could not save the labels to '{path}': {error}") from error


def label_runs(folder: Path, path: Path, ask: Callable[[str], str] = input) -> int:
    """Ask about each answered run that isn't labeled yet. Returns how many were."""
    labels = load_labels(path)
    waiting = [
        (file, trace)
        for trace in load_traces(folder)
        if trace["answer"] is not None and trace["error"] is None
        if (file := _trace_file(folder, trace)) not in labels
    ]
    # Seeing the verdict would sway the person, and the comparison would mean less.
    print(f"{len(waiting)} runs to label. You see what the judge sees, not its verdict.")
    added = 0
    for file, trace in waiting:
        print(f"\n{'=' * 60}\n{file.name}\n\n{format_evidence(trace)}\n")
        reply = ""
        while reply not in ("y", "n", "s", "q"):
            try:
                reply = ask(QUESTION).strip().lower()[:1]
            except EOFError:
                reply = "q"
        if reply == "q":
            break
        if reply == "y" or reply == "n":
            labels[file] = reply == "y"
            added += 1
            save_labels(labels, path)
    print(f"\n{added} labeled, {len(labels)} in total in {path}")
    return added


def format_evidence(trace: Trace) -> str:
    image = "\n[an image the judge sees; open the trace to view it]"
    return "".join(
        part["text"] if part["type"] == "input_text" else image
        for part in describe_run(trace)
    )


def _trace_file(folder: Path, trace: Trace) -> Path:
    name = trace_name(trace["case_number"], trace["repeat"])
    return (folder / f"{name}.json").resolve()
