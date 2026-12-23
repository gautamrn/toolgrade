"""Connect to MCP servers."""

import asyncio

from mcp import Client, MCPError, StdioServerParameters, Tool

DEFAULT_TIMEOUT = 30.0


class ConnectError(Exception):
    """The server could not be started or did not respond as an MCP server."""


async def fetch_tools(
    server: StdioServerParameters, timeout: float = DEFAULT_TIMEOUT
) -> list[Tool]:
    """Start a stdio server and return every tool it lists.

    Raises ConnectError if the server is broken or takes over `timeout` seconds.
    """
    name = server.command
    try:
        async with asyncio.timeout(timeout):
            return await _list_all_tools(server)
    # TimeoutError is a kind of OSError, so it has to be caught first.
    except TimeoutError as error:
        raise ConnectError(f"'{name}' did not respond within {timeout:g}s") from error
    except OSError as error:
        raise ConnectError(f"could not start '{name}': {error.strerror}") from error
    except MCPError as error:
        raise ConnectError(f"MCP connection to '{name}' failed: {error}") from error
    except ExceptionGroup as group:
        _, unexpected = group.split(MCPError)
        if unexpected is not None:
            raise
        reason = _first_error(group)
        raise ConnectError(f"MCP connection to '{name}' failed: {reason}") from group


async def _list_all_tools(server: StdioServerParameters) -> list[Tool]:
    tools: list[Tool] = []
    cursor: str | None = None

    async with Client(server) as client:
        while True:
            page = await client.list_tools(cursor=cursor)
            tools.extend(page.tools)
            if page.next_cursor is None:
                return tools
            cursor = page.next_cursor


def _first_error(error: Exception) -> Exception:
    """Unwrap nested exception groups down to a real error."""
    while isinstance(error, ExceptionGroup):
        error = error.exceptions[0]
    return error
