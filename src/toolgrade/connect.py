"""Connect to MCP servers."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TextIO
from urllib.parse import urlsplit

import httpx2
from mcp import Client, MCPError, StdioServerParameters, Tool
from mcp.client.stdio import stdio_client

DEFAULT_TIMEOUT = 30.0

# A command to start (stdio) or the URL of a running server (streamable HTTP).
Server = StdioServerParameters | str

CONNECTION_ERRORS = (MCPError, httpx2.TransportError, httpx2.InvalidURL)


class ConnectError(Exception):
    """The server could not be reached or did not respond as an MCP server."""


async def fetch_tools(server: Server, timeout: float = DEFAULT_TIMEOUT) -> list[Tool]:
    """Connect to a server and return every tool it lists."""
    async with connect(server, timeout) as (_, tools):
        return tools


@asynccontextmanager
async def connect(
    server: Server, timeout: float = DEFAULT_TIMEOUT, log: TextIO | None = None
) -> AsyncIterator[tuple[Client, list[Tool]]]:
    """Connect to a server, and give a client for it and every tool it lists.

    Raises ConnectError if the server is broken or takes over `timeout` seconds to
    connect. The time spent using the client afterwards doesn't count. A local
    server's messages go to the file `log`, or to the terminal without one.
    """
    name = _display_name(server)
    target = server
    if log and isinstance(server, StdioServerParameters):
        target = stdio_client(server, errlog=log)
    caller_error: Exception | None = None
    try:
        async with (
            asyncio.timeout(timeout) as limit,
            Client(target, validate_tool_results=False) as client,
        ):
            tools = await _list_all_tools(client)
            limit.reschedule(None)
            try:
                yield client, tools
            # The client would wrap this in a group, so raise it once that's closed.
            except Exception as error:
                caller_error = error
    # TimeoutError is a kind of OSError, so it has to be caught first.
    except TimeoutError as error:
        raise ConnectError(f"'{name}' did not respond within {timeout:g}s") from error
    except OSError as error:
        raise ConnectError(f"could not start '{name}': {error.strerror}") from error
    except CONNECTION_ERRORS as error:
        raise ConnectError(f"MCP connection to '{name}' failed: {error}") from error
    except ExceptionGroup as group:
        _, unexpected = group.split(CONNECTION_ERRORS)
        if unexpected is not None:
            raise
        reason = _first_error(group)
        raise ConnectError(f"MCP connection to '{name}' failed: {reason}") from group
    if caller_error is not None:
        raise caller_error


async def _list_all_tools(client: Client) -> list[Tool]:
    tools: list[Tool] = []
    cursor: str | None = None
    while True:
        page = await client.list_tools(cursor=cursor)
        tools.extend(page.tools)
        if page.next_cursor is None:
            return tools
        cursor = page.next_cursor


def _display_name(server: Server) -> str:
    """Name a server in messages without leaking credentials from its URL."""
    if isinstance(server, StdioServerParameters):
        return server.command
    return urlsplit(server).netloc.rpartition("@")[2]


def _first_error(error: Exception) -> Exception:
    """Unwrap nested exception groups down to a real error."""
    while isinstance(error, ExceptionGroup):
        error = error.exceptions[0]
    return error
