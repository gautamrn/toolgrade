"""Connect to MCP servers."""

from mcp import Client, StdioServerParameters, Tool


async def fetch_tools(server: StdioServerParameters) -> list[Tool]:
    """Start a stdio server and return every tool it lists."""
    tools: list[Tool] = []
    cursor: str | None = None

    async with Client(server) as client:
        while True:
            page = await client.list_tools(cursor=cursor)
            tools.extend(page.tools)
            if page.next_cursor is None:
                return tools
            cursor = page.next_cursor
