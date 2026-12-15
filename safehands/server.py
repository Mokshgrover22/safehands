"""SafeHands MCP server: a file/system toolset where safety is enforced in code, not prompts."""
try:  # mcp >= 2.x
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP

import tools

mcp = FastMCP("safehands")
for _group, _fn in tools.TOOLS.values():
    mcp.tool()(_fn)

if __name__ == "__main__":
    mcp.run()
