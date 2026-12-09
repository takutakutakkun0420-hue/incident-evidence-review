"""Exercise the public CLI, localhost API and optional MCP stdio transport."""
from __future__ import annotations

import asyncio
from http.server import ThreadingHTTPServer
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import urlopen

from incident_review.evaluation import evaluate
from incident_review.http_app import Handler

ROOT = Path(__file__).resolve().parents[1]


class PublicInterfaceTests(unittest.TestCase):
    def test_evaluation_and_cli(self):
        self.assertTrue(evaluate()["passed"])
        cmd = [sys.executable, "-m", "incident_review", "review"]
        review = subprocess.run(cmd + ["checkout-rollout"], cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(review.stdout)["evidence_ids"], ["E2", "E3", "E4"])
        invalid = subprocess.run(cmd + ["missing-case"], cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(invalid.returncode, 0)

    def test_local_api(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(origin + "/api/cases", timeout=3) as response:
                    payload = json.load(response)
                self.assertEqual(len(payload["cases"]), evaluate()["case_count"])
                checkout = next(x for x in payload["cases"] if x["case"]["id"] == "checkout-rollout")
                self.assertEqual(checkout["counterfactuals"]["E3"]["disposition"], "insufficient")
                self.assertEqual(checkout["counterfactuals"]["E1"], checkout["analysis"])
                mixed = next(x for x in payload["cases"] if x["case"]["id"] == "mixed-signals")
                self.assertFalse(mixed["draft_audit"]["v1"]["accepted"])
                self.assertTrue(mixed["draft_audit"]["v2"]["accepted"])
                with urlopen(origin + "/", timeout=3) as response:
                    self.assertIn(b"Evidence timeline", response.read())
                with self.assertRaises(HTTPError) as error:
                    urlopen(origin + "/cases/silent-monitor.json", timeout=3)
                self.assertEqual(error.exception.code, 404)
            finally:
                server.shutdown()
                thread.join(timeout=3)

    @unittest.skipUnless(find_spec("mcp"), "optional MCP SDK is not installed")
    def test_mcp_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def exercise():
            params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "run_mcp.py")])
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    inventory = await session.list_tools()
                    self.assertEqual({tool.name for tool in inventory.tools},
                                     {"list_cases", "inspect_case", "advisory_packet"})
                    self.assertTrue(all(tool.annotations.readOnlyHint for tool in inventory.tools))
                    catalog = await session.call_tool("list_cases", {})
                    self.assertFalse(catalog.isError)
                    result = await session.call_tool("inspect_case", {"case_id": "mixed-signals"})
                    self.assertFalse(result.isError)
                    self.assertEqual(result.structuredContent["analysis"]["disposition"], "insufficient")
                    packet = await session.call_tool("advisory_packet", {"case_id": "checkout-rollout"})
                    self.assertFalse(packet.isError)
                    self.assertEqual(len(packet.structuredContent["evidence"]), 3)
                    unknown = await session.call_tool("inspect_case", {"case_id": "../secret"})
                    self.assertTrue(unknown.isError)

        asyncio.run(asyncio.wait_for(exercise(), timeout=30))


if __name__ == "__main__":
    unittest.main()
