"""Case-locked evidence reads. Only synthetic windows included in this release are addressable."""
import json
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

DIRECTORY = Path(__file__).resolve().parents[1] / "evals" / "tool-loop"
SOURCES = ("metrics", "release", "health")


def load_window(case_id):
    windows = json.loads((DIRECTORY / "windows.json").read_text(encoding="utf-8"))
    if case_id not in windows:
        raise ValueError("Unknown synthetic window")
    return windows[case_id]


def create_window_server(case_id):
    window = load_window(case_id)
    server = FastMCP("Service window review")
    hints = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)

    def result(source):
        return {"case": case_id, "source": source, "rows": window["observations"][source]}

    @server.tool(annotations=hints, structured_output=True)
    def read_metrics() -> dict[str, Any]:
        """Read the request counter log for the assigned window."""
        return result("metrics")

    @server.tool(annotations=hints, structured_output=True)
    def read_release() -> dict[str, Any]:
        """Read the deployment log for the assigned window."""
        return result("release")

    @server.tool(annotations=hints, structured_output=True)
    def read_health() -> dict[str, Any]:
        """Read probe and workload readiness logs for the assigned window."""
        return result("health")

    return server
