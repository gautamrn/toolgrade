import asyncio
import sys
from pathlib import Path

import pytest
from mcp import StdioServerParameters

from toolgrade.connect import ConnectError, fetch_tools

PAGED_SERVER = str(Path(__file__).parent / "servers" / "paged.py")


def test_fetch_tools_collects_every_page():
    server = StdioServerParameters(command=sys.executable, args=[PAGED_SERVER])

    tools = asyncio.run(fetch_tools(server))

    assert [tool.name for tool in tools] == ["first", "second", "third"]


def test_fetch_tools_gives_up_on_endless_pages():
    server = StdioServerParameters(
        command=sys.executable, args=[PAGED_SERVER, "--endless"]
    )

    with pytest.raises(ConnectError, match="did not respond within 3s"):
        asyncio.run(fetch_tools(server, timeout=3))
