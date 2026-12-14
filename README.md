# SafeHands MCP

A local-first MCP server with policy-gated file tools, human approvals, dry-run mode, an undo journal, and a tamper-evident audit log. The current agent organizes files in Downloads using extension rules and an optional local Ollama model for unknown file names. It calls the SafeHands MCP tools; it does not bypass their policy checks.

## Project layout

- [`safehands/`](safehands/) � MCP server, dashboard, CLI, policy core, tools, agent, and safety checks. Start with [`safehands/README.md`](safehands/README.md).
- [`inspector-source/`](inspector-source/) � upstream MCP Inspector source included for local protocol testing; see its upstream license and documentation.
- [`Run-MokshInspector.ps1`](Run-MokshInspector.ps1) � project launcher for the Inspector and SafeHands server.
- [`MCP_INSPECTOR_VERSION.txt`](MCP_INSPECTOR_VERSION.txt) � pinned Inspector version.
- [`docs/PROJECT_NOTES.md`](docs/PROJECT_NOTES.md) � current architecture, safety boundaries, and next development steps.

## Quick start

Create the Python environment and follow the setup instructions in [`safehands/README.md`](safehands/README.md). The server and agent start in dry-run mode. Keep the dashboard URL private.

## Current scope

SafeHands currently includes one file-organizing agent. A multi-role company agent team is a future direction, not a feature in this build. The project guide PDF is kept out of the repository because it contains local machine details and file paths.
