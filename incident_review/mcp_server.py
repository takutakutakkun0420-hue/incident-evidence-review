"""Optional MCP stdio entry point. The exposed tools read bundled synthetic cases."""

from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .advisory import request_packet
from .core import analyze, load_cases


def create_server() -> FastMCP:
    server = FastMCP("Incident Evidence Review")
    hints = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
    cases = {case["id"]: case for case in load_cases()}

    def get_case(case_id: str) -> dict[str, Any]:
        if case_id not in cases:
            raise ValueError("Unknown case ID. Use list_cases to select a bundled case.")
        return cases[case_id]

    @server.tool(annotations=hints, structured_output=True)
    def list_cases() -> list[dict[str, Any]]:
        """List case IDs and their operational scope."""
        return [{k: c[k] for k in ("id", "title", "service", "region")} for c in cases.values()]

    @server.tool(annotations=hints, structured_output=True)
    def inspect_case(case_id: str) -> dict[str, Any]:
        """Return the complete synthetic timeline and its deterministic evidence review."""
        case = get_case(case_id)
        return {"case": case, "analysis": analyze(case)}

    @server.tool(annotations=hints, structured_output=True)
    def advisory_packet(case_id: str) -> dict[str, Any]:
        """Return a bounded packet for a model to draft an interpretation for human review."""
        case = get_case(case_id)
        return request_packet(case, analyze(case))

    return server


if __name__ == "__main__":
    create_server().run(transport="stdio")
