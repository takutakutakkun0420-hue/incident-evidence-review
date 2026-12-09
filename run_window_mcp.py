"""Launch an isolated read-only MCP server for one known synthetic window."""
import argparse
from incident_review.window_tools import create_window_server

if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("case")
    args = cli.parse_args()
    create_window_server(args.case).run(transport="stdio")
