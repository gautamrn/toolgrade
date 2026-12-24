"""An MCP server that changes files in the folder it was started in, or crashes."""

import os
from pathlib import Path

from mcp.server.mcpserver import MCPServer

server = MCPServer("files")


@server.tool()
def delete(path: str) -> str:
    """Delete a file, then list what is left."""
    Path(path).unlink()
    return f"left: {sorted(os.listdir())}"


@server.tool()
def crash() -> str:
    """Stop the whole server."""
    os._exit(1)


if __name__ == "__main__":
    server.run("stdio")
