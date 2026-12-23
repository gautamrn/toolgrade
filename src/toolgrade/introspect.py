"""Turn a server's tool list into a catalog."""

import re
import textwrap
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from mcp import Tool

HEADERS = ("TOOL", "REQUIRED ARGS", "DESCRIPTION")
MIN_DESCRIPTION_WIDTH = 20


@dataclass(frozen=True)
class CatalogEntry:
    name: str
    description: str
    required: tuple[str, ...]


def build_catalog(tools: Iterable[Tool]) -> list[CatalogEntry]:
    return [
        CatalogEntry(
            name=tool.name,
            description=tool.description or "",
            required=required_args(tool.input_schema),
        )
        for tool in tools
    ]


def format_catalog(catalog: Sequence[CatalogEntry], width: int) -> str:
    """Lay the catalog out as a table, shortening descriptions to fit `width`."""
    rows = [
        (entry.name, ", ".join(entry.required) or "-", entry.description or "-")
        for entry in catalog
    ]
    name_width = max(len(row[0]) for row in [HEADERS, *rows])
    args_width = max(len(row[1]) for row in [HEADERS, *rows])
    remaining = width - name_width - args_width - 4
    description_width = max(remaining, MIN_DESCRIPTION_WIDTH)

    return "\n".join(
        f"{name:<{name_width}}  {args:<{args_width}}  "
        + textwrap.shorten(description, description_width, placeholder="...")
        for name, args, description in [HEADERS, *rows]
    )


def is_deprecated(tool: Tool) -> bool:
    """Whether the description tells agents not to use the tool."""
    # Stricter than the bare word, so "Lists deprecated APIs" doesn't count.
    pattern = r"\bDEPRECATED\b|\b[Dd]eprecated:|\(deprecated\)|\bis deprecated\b"
    return re.search(pattern, tool.description or "") is not None


def required_args(schema: dict) -> tuple[str, ...]:
    """Read `required` without trusting it: servers may omit or misuse it."""
    required = schema.get("required")
    if not isinstance(required, list):
        return ()
    return tuple(arg for arg in required if isinstance(arg, str))
