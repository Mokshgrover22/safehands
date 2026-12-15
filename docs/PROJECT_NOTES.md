# SafeHands project notes

## Current product

SafeHands is a local-first MCP server for controlled file operations. Its Downloads organizer is the first agent workflow: Python rules sort known file types, and an optional local Ollama model suggests categories for unknown file names. Model output is checked against an allowlist before it becomes a proposed move. The agent invokes tools over MCP rather than modifying files directly.

## Safety boundaries

- Start in dry-run mode and inspect the proposed work before enabling live changes.
- The policy file defines allowed folders; unlisted paths are denied.
- Mutating tools enforce path policy, approval requirements, rate limits, and overwrite protection.
- Moves are recorded for undo; tool decisions are written to an audit chain.
- Personal folders should remain denied unless there is a specific, reviewed need.
- The local language model can make mistakes; unknown or invalid categories fall back to `Other`.
- The agent does not schedule itself. The Inspector is for local development and should not be exposed as a public service.

## Current development sequence

1. Run the existing safety checks and agent checks in a disposable test environment.
2. Review the dry-run plan against a representative Downloads folder.
3. Test unknown file names with the local model and confirm incorrect suggestions remain harmless.
4. Only then consider carefully capped live moves, with a fresh backup and undo review.
5. Design additional role-specific agents as separate workflows with narrowly scoped MCP tools and human approval for consequential actions.

## Not implemented yet

- A multi-agent CEO/specialist company workflow.
- Scheduled or unattended runs.
- Cloud model integrations or paid APIs.
- Real-estate-specific workflows.
