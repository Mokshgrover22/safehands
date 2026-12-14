# SafeHands MCP Server

An MCP server where safety is enforced in code, not in prompts.

## Setup
    python -m venv venv
    venv/bin/pip install -r requirements.txt      # Windows: venv\Scripts\pip
    python tests.py                                # should print: All 19 checks passed.

## Connect to Claude Desktop (claude_desktop_config.json)
    {
      "mcpServers": {
        "safehands": {
          "command": "/FULL/PATH/TO/venv/bin/python",
          "args": ["/FULL/PATH/TO/safehands/server.py"]
        }
      }
    }

## Test without any AI
    npx @modelcontextprotocol/inspector /FULL/PATH/TO/venv/bin/python /FULL/PATH/TO/server.py

## Dashboard (easiest way to control it)
    python dashboard.py        # opens your browser: overview, tool runner, approvals, activity log, policy
Edit dashboard.html to restyle it (colors are variables at the top). Keep the printed link private.

## Or control it from the command line with cli.py
    python cli.py pending      # actions waiting for approval
    python cli.py approve 3    # approve one exact action, once
    python cli.py deny 3
    python cli.py undo         # reverse last file move
    python cli.py verify       # detect audit-log tampering
    python cli.py live         # turn OFF dry-run (starts in dry-run!)
    python cli.py dry          # turn dry-run back on

Config lives in ~/.safehands/policy.json (folders, rate limit, approval timeout).
Starts in DRY-RUN: moves are only logged until you run `python cli.py live`.

## The agent (organizes Downloads)
    ollama pull qwen2.5:3b            # one-time, ~2 GB
    python agent.py                   # dry run by default: shows what it WOULD move
    python agent.py --no-model        # rules only, never calls the model
    python tests_agent.py             # 14 checks with a fake model
Review the dashboard Activity tab, then `python cli.py live` (or the dashboard switch) to allow real moves.
