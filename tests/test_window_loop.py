"""Case-locked model reads, final counter accuracy, and explicit provider boundary."""
import asyncio
from importlib.util import find_spec
import json
from pathlib import Path
import unittest
from unittest.mock import patch


@unittest.skipUnless(find_spec("mcp"), "pinned MCP SDK is required for the window loop")
class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from incident_review import tool_loop
        cls.module = tool_loop

    def fixture(self, case="R17"):
        trace = json.loads((self.module.DIRECTORY / "traces" / f"{case}.json").read_text())
        return trace["turns"][-1]["choice"], [t["observation"] for t in trace["turns"][:-1]]

    def test_replay_through_stdio(self):
        report = asyncio.run(self.module.replay())
        archive = json.loads((self.module.SERVER.parent / "artifacts/tool-loop-replay.json").read_text())
        self.assertEqual(report, archive)
        self.assertTrue(all(case["decision_matches_label"] and case["counter_verified"] for case in report["cases"]))

    def test_numerical_contradiction_with_correct_citations(self):
        final, evidence = self.fixture()
        self.module.validate_finish(final, evidence)
        for claim in [{"failures": 0}, {"requests": 1000}, {"failures": True}, {"ref": "A4"}]:
            with self.subTest(claim=claim), self.assertRaisesRegex(ValueError, "metric_claim|counter_values"):
                self.module.validate_finish({**final, "metric": {**final["metric"], **claim}}, evidence)

    def test_citations_and_decision(self):
        final, evidence = self.fixture()
        for change in [{"citations": ["unseen"]}, {"citations": ["K3", "K3"]},
                       {"citations": ["K3"]}, {"decision": "no_impact_observed"}, {"metric": None}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.module.validate_finish({**final, **change}, evidence)
        with self.assertRaises(ValueError):
            self.module.validate_finish({"action":"finish", "decision":"seek_more_evidence",
                                         "metric":None, "citations":[]}, [])

    def test_missing_probe_cannot_support_clean_window(self):
        final, evidence = self.fixture("R29")
        healthy = {**final, "decision": "no_impact_observed"}
        with self.assertRaisesRegex(ValueError, "passing_probe"):
            self.module.validate_finish(healthy, evidence)
        evidence[1]["rows"][0]["text"] = "10:05:00Z probe recorder: passed=4 attempts=4 target=quote-preview"
        self.module.validate_finish(healthy, evidence)
        for text in ["10:05:00Z probe recorder: passed=0 attempts=0 target=quote-preview",
                     "10:05:00Z probe recorder: passed=3 attempts=4 target=quote-preview",
                     "10:05:00Z probe recorder: passed=4 attempts=4 target=other",
                     "09:35:00Z probe recorder: passed=4 attempts=4 target=quote-preview"]:
            evidence[1]["rows"][0]["text"] = text
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "passing_probe"):
                self.module.validate_finish(healthy, evidence)

    def test_case_scope_anchors_metric_and_workload(self):
        final, evidence = self.fixture()
        for obs in evidence:
            if obs["source"] == "metrics":
                obs["rows"][0]["text"] = obs["rows"][0]["text"].replace("order-preview", "other")
        with self.assertRaisesRegex(ValueError, "different_metric_service"):
            self.module.validate_finish(final, evidence)
        final, evidence = self.fixture()
        for obs in evidence:
            if obs["source"] in ("release", "health"):
                obs["rows"][0]["text"] = obs["rows"][0]["text"].replace("preview-canary", "other")
        with self.assertRaisesRegex(ValueError, "revision_chain"):
            self.module.validate_finish(final, evidence)

    def test_revision_chain_identity_and_event_order(self):
        final, evidence = self.fixture()
        original = evidence[2]["rows"][0]["text"]
        for text in [original.replace("c87", "d19"), original.replace("10:04:00Z", "10:07:00Z"),
                     original.replace("preview-canary", "another-canary"), original.replace("4 pods", "0 pods")]:
            evidence[2]["rows"][0]["text"] = text
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "revision_chain"):
                self.module.validate_finish(final, evidence)

    def test_repeated_read_rejected_before_next_dispatch(self):
        turns = []
        def repeat(scope, reads, index):
            return {"action": "read", "source": "metrics"}, None
        with self.assertRaisesRegex(ValueError, "repeated"):
            asyncio.run(self.module.review("R29", repeat, turns))
        self.assertEqual(len(turns), 2)
        self.assertIn("observation", turns[0])
        self.assertNotIn("observation", turns[1])

    def test_case_selection_and_unknown_action(self):
        with self.assertRaisesRegex(ValueError, "Unknown synthetic"):
            asyncio.run(self.module.review("../unrelated", None, []))
        def invalid(scope, reads, index):
            return {"action": "read", "source": "other"}, None
        with self.assertRaisesRegex(ValueError, "out_of_scope"):
            asyncio.run(self.module.review("R17", invalid, []))

    def test_claude_adapter_request_and_failure_accounting(self):
        with patch.dict("os.environ", {"ANTHROPIC_API_KEY": "test-example"}), patch(
                "incident_review.tool_loop.http.client.HTTPSConnection") as http:
            policy = self.module.ClaudeChoices("example-model")
            response = http.return_value.getresponse.return_value
            response.status = 200
            text = '{"action":"read","source":"metrics"}'
            response.read.return_value = json.dumps({"role":"assistant", "stop_reason":"end_turn",
                "model":"example-model", "usage":{"input_tokens":2,"output_tokens":4},
                "content":[{"type":"text","text":text}]}).encode()
            result, metadata = policy({"case": "R17"}, [], 0)
            self.assertEqual(result, {"action":"read","source":"metrics"})
            self.assertEqual(metadata, {"attempt": 1})
            request = json.loads(http.return_value.request.call_args.args[2])
            self.assertEqual(json.loads(request["messages"][0]["content"]), {"scope":{"case":"R17"},"prior_reads":[]})
            self.assertNotIn("test-example", str(policy.attempts))
            self.assertEqual(policy.attempts[0]["usage"]["output_tokens"], 4)
            response.status = 429
            with self.assertRaisesRegex(RuntimeError, "429"):
                policy({"case": "R17"}, [], 1)
            self.assertEqual(policy.attempts[1]["http_status"], 429)


if __name__ == "__main__":
    unittest.main()
