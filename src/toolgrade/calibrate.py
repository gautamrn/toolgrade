"""Measure how often the judge agrees with a person's labels."""

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from toolgrade.judge import Verdict, load_verdicts, verdicts_path

# For a 95% interval.
Z = 1.96


@dataclass(frozen=True)
class Pair:
    file: Path
    person: bool
    judge: Verdict


def pair_labels(labels: dict[Path, bool], model: str) -> tuple[list[Pair], int]:
    """Match each label with the judge's verdict. Also returns how many had none."""
    saved: dict[Path, dict[str, Verdict]] = {}
    pairs = []
    for file, label in sorted(labels.items()):
        if file.parent not in saved:
            saved[file.parent] = load_verdicts(verdicts_path(file.parent, model))
        verdict = saved[file.parent].get(file.stem)
        if verdict is not None:
            pairs.append(Pair(file, label, verdict))
    return pairs, len(labels) - len(pairs)


def wilson_interval(agreed: int, total: int) -> tuple[float, float]:
    """The range the true agreement rate likely falls in, given this sample."""
    rate = agreed / total
    middle = (rate + Z**2 / (2 * total)) / (1 + Z**2 / total)
    spread = Z * math.sqrt(rate * (1 - rate) / total + Z**2 / (4 * total**2))
    spread /= 1 + Z**2 / total
    return middle - spread, middle + spread


def cohens_kappa(pairs: Sequence[tuple[bool, bool]]) -> float | None:
    """Agreement beyond what chance would give. None if chance explains it all."""
    total = len(pairs)
    observed = sum(a == b for a, b in pairs) / total
    first_yes = sum(a for a, _ in pairs) / total
    second_yes = sum(b for _, b in pairs) / total
    chance = first_yes * second_yes + (1 - first_yes) * (1 - second_yes)
    if chance == 1:
        return None
    return (observed - chance) / (1 - chance)


def format_calibration(pairs: Sequence[Pair], unjudged: int, model: str) -> str:
    lines = []
    if unjudged:
        lines.append(f"{unjudged} labeled runs have no verdict from {model} yet; run")
        lines.append("toolgrade score --judge on their folders first\n")
    if not pairs:
        lines.append("No labeled runs to compare yet")
        return "\n".join(lines)

    # Keyed by (person, judge), each True for "backed".
    both = [(pair.person, pair.judge.grounded) for pair in pairs]
    count = Counter(both)
    agreed = count[True, True] + count[False, False]
    low, high = wilson_interval(agreed, len(pairs))
    kappa = cohens_kappa(both)
    lines += [
        f"{model} compared with your labels on {len(pairs)} runs\n",
        "                    You: backed  You: not backed",
        f"Judge: backed       {count[True, True]:>11}  {count[False, True]:>15}",
        f"Judge: not backed   {count[True, False]:>11}  {count[False, False]:>15}\n",
        f"Agreement: {agreed / len(pairs):.0%} (95% interval {low:.0%} to {high:.0%})",
        f"Kappa, agreement beyond chance: {'-' if kappa is None else f'{kappa:.2f}'}",
    ]
    # Unbacked answers are what the judge is for, so its record on them matters most.
    caught = count[False, False]
    unbacked = caught + count[False, True]
    flagged = caught + count[True, False]
    lines.append(f"Unbacked answers it caught: {_share(caught, unbacked)}")
    lines.append(f"Its flags that you agree with: {_share(caught, flagged)}")

    wrong = [pair for pair in pairs if pair.person != pair.judge.grounded]
    if wrong:
        lines.append("\nDisagreements:")
    for pair in wrong:
        said = "backed" if pair.person else "not backed"
        shown = pair.file
        if shown.is_relative_to(Path.cwd()):
            shown = shown.relative_to(Path.cwd())
        lines.append(f"{shown}: you said {said}")
        lines.append(f"    Judge: {pair.judge.reason}")
    return "\n".join(lines)


def _share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({part / whole:.0%})" if whole else "- (none yet)"
