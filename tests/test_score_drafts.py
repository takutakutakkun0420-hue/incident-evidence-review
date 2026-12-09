"""The scorer must retain coverage denominators and distinguish fabricated support."""

import json
from pathlib import Path
import tempfile
import unittest

from incident_review.core import analyze, load_cases
from tools.score_drafts import score_directory


class DraftScoringTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.cases = load_cases()

    def write_fixture_echo(self, case):
        analysis = analyze(case)
        draft = {"case_id": case["id"], "disposition": analysis["disposition"],
                 "observations": [{"evidence_id": row_id, "interpretation": "Synthetic harness check."}
                                  for row_id in analysis["evidence_ids"]],
                 "review_question": "What should a human check?"}
        self.write(case["id"], draft)
        return draft

    def write(self, case_id, draft):
        (self.directory / f"{case_id}.json").write_text(json.dumps(draft), encoding="utf-8")

    def test_missing_cannot_pass_or_create_measured_accuracy(self):
        report = score_directory(self.directory)
        self.assertFalse(report["passed"])
        self.assertEqual(report["coverage"]["count"], 0)
        self.assertEqual(report["accepted_among_supplied"]["rate"], None)
        self.assertEqual(report["reference_agreement_among_comparable"]["rate"], None)
        self.assertEqual(report["accepted_across_suite"]["out_of"], len(self.cases))

    def test_partial_broken_and_conflicting(self):
        cases = self.cases
        for case in cases[:4]:
            self.write_fixture_echo(case)
        (self.directory / f"{cases[0]['id']}.json").write_text("{", encoding="utf-8")
        wrong = self.write_fixture_echo(cases[1])
        wrong["case_id"] = "another-case"
        self.write(cases[1]["id"], wrong)
        wrong = self.write_fixture_echo(cases[2])
        wrong["disposition"] = "no_impact" if wrong["disposition"] == "supported" else "supported"
        self.write(cases[2]["id"], wrong)
        report = score_directory(self.directory)
        statuses = {row["case_id"]: row["status"] for row in report["cases"]}
        self.assertEqual([statuses[case["id"]] for case in cases[:4]],
                         ["malformed", "wrong_case", "policy_conflict", "validated"])
        self.assertEqual(report["accepted_among_supplied"]["rate"], 0.25)
        self.assertEqual(report["reference_agreement_among_comparable"]["rate"], 0.5)
        self.assertFalse(report["passed"])

    def test_reference_agreement_is_distinct_from_citation_validity(self):
        case = next(case for case in self.cases if analyze(case)["evidence_ids"])
        draft = self.write_fixture_echo(case)
        draft["observations"][0]["evidence_id"] = "NOT-A-CITATION"
        self.write(case["id"], draft)
        report = score_directory(self.directory)
        self.assertEqual(report["reference_agreement_among_comparable"]["rate"], 1.0)
        self.assertEqual(report["accepted_among_supplied"]["rate"], 0.0)

    def test_full_synthetic_harness_pass_is_not_a_model_accuracy_claim(self):
        for case in self.cases:
            self.write_fixture_echo(case)
        self.write("extraneous", {})
        report = score_directory(self.directory)
        self.assertTrue(report["passed"])
        self.assertEqual(report["accepted_across_suite"]["count"], len(self.cases))
        self.assertEqual(report["ignored_json_file_count"], 1)
        self.assertIn("human review", report["semantic_faithfulness"])
