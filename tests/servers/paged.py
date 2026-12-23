"""An MCP server that lists one tool per page, or never stops if run with --endless."""

import asyncio
import sys

from mcp import ListToolsResult, Tool, stdio_server
from mcp.server import Server

NAMES = ["first", "second", "third"]
ENDLESS = "--endless" in sys.argv


async def list_tools(ctx, params):
    page = int(params.cursor) if params and params.cursor else 0
    has_more = ENDLESS or page + 1 < len(NAMES)
    return ListToolsResult(
        tools=[Tool(name=NAMES[page % len(NAMES)], input_schema={"type": "object"})],
        next_cursor=str(page + 1) if has_more else None,
    )


async def main():
    server = Server("paged", on_list_tools=list_tools)
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream, write_stream, server.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())
