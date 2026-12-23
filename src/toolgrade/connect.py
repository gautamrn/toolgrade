"""Connect to MCP servers."""

import asyncio
from urllib.parse import urlsplit

import httpx2
from mcp import Client, MCPError, StdioServerParameters, Tool

DEFAULT_TIMEOUT = 30.0

# A command to start (stdio) or the URL of a running server (streamable HTTP).
Server = StdioServerParameters | str

CONNECTION_ERRORS = (MCPError, httpx2.TransportError, httpx2.InvalidURL)


class ConnectError(Exception):
    """The server could not be reached or did not respond as an MCP server."""


async def fetch_tools(server: Server, timeout: float = DEFAULT_TIMEOUT) -> list[Tool]:
    """Connect to a server and return every tool it lists.

    Raises ConnectError if the server is broken or takes over `timeout` seconds.
    """
    name = _display_name(server)
    try:
        async with asyncio.timeout(timeout):
            return await _list_all_tools(server)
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


async def _list_all_tools(server: Server) -> list[Tool]:
    tools: list[Tool] = []
    cursor: str | None = None

    async with Client(server) as client:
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
