"""Absolute-path entry point usable from any Claude Code or Codex working directory."""

from incident_review.mcp_server import create_server

if __name__ == "__main__":
    create_server().run(transport="stdio")
