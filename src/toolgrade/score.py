"""Grade a run against its case. Code checks what it can; a judge gets the rest."""

from collections.abc import Sequence

from toolgrade.cases import Case


def chose_right_tool(case: Case, called: Sequence[str]) -> bool | None:
    """Whether the agent's calls match what the case expects. None if code can't tell.

    `called` has the name of every call the agent made, in order.
    """
    if case.expected_tool is None:
        # Looking around before refusing is fine, so only the answer shows a refusal.
        return None
    accepted = (case.expected_tool, *case.also_accept)
    used = any(name in accepted for name in called)
    if case.kind == "missing_info":
        # Calling the tool means the agent guessed the value instead of asking.
        return not used
    return used
