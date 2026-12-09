"""Network-free checks of the draft boundary and provider adapter."""

import copy
import json
import os
import unittest
from unittest.mock import patch

from incident_review import advisory


class AdvisoryTests(unittest.TestCase):

    def setUp(self):
        self.case = {
            "id": "sample", "service": "catalog", "opened_at": "2026-01-01T04:00:00Z",
            "brief": "Private contextual notes must stay local.",
            "evidence": [
                {"id": "A", "at": "04:00", "source": "apm", "service": "catalog",
                 "kind": "error", "summary": "Failures rose in the new revision.", "internal": "unused"},
                {"id": "B", "at": "03:59", "source": "ci", "service": "catalog",
                 "kind": "deploy", "summary": "A new revision was deployed."},
                {"id": "C", "at": "03:54", "source": "infra", "service": "jobs",
                 "kind": "other", "summary": "UNSELECTED ROW"},
            ],
        }
        self.analysis = {"case_id": "sample", "disposition": "supported", "hypothesis": "HIDDEN",
                         "evidence_ids": ["B", "A"], "next_step": "HIDDEN", "rationale": "HIDDEN"}
        self.draft = {"case_id": "sample", "disposition": "supported",
                      "observations": [{"evidence_id": "B", "interpretation": "Revision changed."},
                                       {"evidence_id": "A", "interpretation": "Failures followed."}],
                      "review_question": "Can a reviewer confirm the change window?"}

    def test_minimized_packet(self):
        packet = advisory.request_packet(self.case, self.analysis)
        self.assertEqual([row["id"] for row in packet["evidence"]], ["B", "A"])
        contents = json.dumps(packet)
        for excluded in ("UNSELECTED ROW", "HIDDEN", "Private contextual", "unused"):
            with self.subTest(excluded=excluded):
                self.assertNotIn(excluded, contents)
        self.assertEqual(set(packet["evidence"][0]), set(advisory.EVIDENCE_FIELDS))

    def test_empty_slice_can_abstain(self):
        self.analysis.update(disposition="insufficient", evidence_ids=[])
        self.draft.update(disposition="insufficient", observations=[])
        self.assertEqual(advisory.validate_draft(self.case, self.analysis, self.draft), self.draft)

    def test_wrong_case_or_conflicting_decision_rejected(self):
        for change in ({"case_id": "other"}, {"disposition": "no_impact"}, {"approved": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                advisory.validate_draft(self.case, self.analysis, {**self.draft, **change})

    def test_unknown_repeated_missing_and_unselected_citations_rejected(self):
        for citations in (["A", "Z"], ["A", "A"], ["A"], ["A", "C"], [None, "B"], [1, "B"]):
            with self.subTest(citations=citations), self.assertRaises(ValueError):
                rows = [{"evidence_id": cid, "interpretation": "Claim."} for cid in citations]
                advisory.validate_draft(self.case, self.analysis, {**self.draft, "observations": rows})

    def test_plain_text_bounds_and_keys(self):
        for key, val in (("interpretation", " "), ("interpretation", 3),
                         ("interpretation", "a" * 321), ("interpretation", "hidden\x1b[2J"),
                         ("command", "a"), ("human_approved", True)):
            draft = copy.deepcopy(self.draft)
            draft["observations"][0][key] = val
            with self.subTest(key=key, val=val), self.assertRaises(ValueError):
                advisory.validate_draft(self.case, self.analysis, draft)
        for question in (None, False, "a" * 241, "two\nlines"):
            with self.subTest(question=question), self.assertRaises(ValueError):
                advisory.validate_draft(self.case, self.analysis, {**self.draft, "review_question": question})

    def test_rejects_ambiguous_case_evidence(self):
        with self.assertRaises(ValueError):
            advisory.request_packet(self.case, {**self.analysis, "case_id": "foreign"})
        with self.assertRaises(ValueError):
            advisory.request_packet(self.case, {**self.analysis, "evidence_ids": ["unknown"]})
        self.case["evidence"].append(self.case["evidence"][0])
        with self.assertRaises(ValueError):
            advisory.request_packet(self.case, self.analysis)

    def test_strict_json(self):
        for value in ('{"a":1,"a":2}', '[1]', 'null', 'NaN', '{"x":Infinity}', 'not JSON',
                      'x' * (advisory.MAX_RESPONSE_BYTES + 1), '{"a":1}'.encode("utf-16")):
            with self.subTest(value=str(value)[:10]), self.assertRaises(ValueError):
                advisory.parse_draft(value)

    @patch("incident_review.advisory.http.client.HTTPSConnection")
    def test_explicit_credential_only(self, connection):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(advisory.validate_draft(self.case, self.analysis, self.draft), self.draft)
            with self.assertRaisesRegex(ValueError, "ANTHROPIC_API_KEY"):
                advisory.call_anthropic(self.case, self.analysis, "test-model")
            connection.assert_not_called()

    @patch("incident_review.advisory.http.client.HTTPSConnection")
    def test_completed_mocked_response_and_no_tool_payload(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        text = json.dumps(self.draft)
        response.read.return_value = json.dumps({
            "role": "assistant", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": text}],
        }).encode("utf-8")
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-value"}):
            actual = advisory.call_anthropic(self.case, self.analysis, "test-model")
        self.assertEqual(actual, self.draft)
        connection.assert_called_once_with("api.anthropic.com", timeout=30)
        request = connection.return_value.request.call_args
        self.assertEqual(request.args, ("POST", "/v1/messages"))
        payload = json.loads(request.kwargs["body"])
        self.assertNotIn("tools", payload)
        self.assertEqual(payload["system"], advisory.INSTRUCTIONS)
        self.assertNotIn("HIDDEN", payload["messages"][0]["content"])
        connection.return_value.close.assert_called_once()

    @patch("incident_review.advisory.http.client.HTTPSConnection")
    def test_provider_failure_and_partial_messages(self, connection):
        response = connection.return_value.getresponse.return_value
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-value"}):
            for status in (302, 401, 429):
                response.status = status
                response.read.side_effect = AssertionError("do not surface provider error bodies")
                with self.subTest(status=status), self.assertRaisesRegex(RuntimeError, str(status)):
                    advisory.call_anthropic(self.case, self.analysis, "test-model")
            response.status = 200
            response.read.side_effect = None
            for reason, block in (("max_tokens", {"type": "text", "text": json.dumps(self.draft)}),
                                  ("end_turn", {"type": "tool_use", "name": "untrusted"})):
                response.read.return_value = json.dumps({
                    "role": "assistant", "stop_reason": reason, "content": [block],
                }).encode("utf-8")
                with self.subTest(reason=reason), self.assertRaises(ValueError):
                    advisory.call_anthropic(self.case, self.analysis, "test-model")
            response.read.return_value = b" " * (advisory.MAX_RESPONSE_BYTES + 1)
            with self.assertRaisesRegex(ValueError, "size limit"):
                advisory.call_anthropic(self.case, self.analysis, "test-model")


if __name__ == "__main__":
    unittest.main()
