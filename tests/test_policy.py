"""Boundary checks for the read-only triage policy. No network or SDK required."""

import copy
import unittest
from datetime import datetime, timedelta

from incident_review.core import analyze, load_cases


class PolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = {case["id"]: case for case in load_cases()}

    def snapshot(self, case_id):
        return copy.deepcopy(self.cases[case_id])

    def set_age(self, case, row_id, minutes):
        cutoff = datetime.fromisoformat(case["opened_at"].replace("Z", "+00:00"))
        row = next(row for row in case["evidence"] if row["id"] == row_id)
        row["at"] = (cutoff - timedelta(minutes=minutes)).isoformat()

    def test_observation_windows_include_exact_boundary(self):
        case = self.snapshot("checkout-rollout")
        self.set_age(case, "E2", 25)
        self.set_age(case, "E3", 16)
        self.set_age(case, "E4", 10)
        self.assertEqual(analyze(case)["hypothesis"], "rollout_regression")
        # One second beyond the permitted first-to-last span.
        self.set_age(case, "E2", 25 + 1 / 60)
        self.assertEqual(analyze(case)["disposition"], "insufficient")
        # A sequence can be well ordered and still finish too far in the past.
        self.set_age(case, "E2", 24)
        self.set_age(case, "E4", 10 + 1 / 60)
        self.assertEqual(analyze(case)["disposition"], "insufficient")

    def test_ties_cannot_establish_precedence(self):
        case = self.snapshot("checkout-rollout")
        self.set_age(case, "E3", 12)  # Deployment and readiness failure share the same time.
        self.assertEqual(analyze(case)["disposition"], "insufficient")

    def test_future_and_cross_region_rows_cannot_change_decision(self):
        case = self.snapshot("checkout-rollout")
        expected = analyze(case)
        sample = self.snapshot("catalog-healthy")["evidence"][-1]
        future = dict(sample, id="E8", service=case["service"], at=case["opened_at"])
        outside_region = dict(future, id="E9", region="us-east-2")
        case["evidence"].extend([future, outside_region])
        self.set_age(case, "E8", -1)
        self.set_age(case, "E9", 1)
        self.assertEqual(analyze(case), expected)

    def test_later_health_evidence_changes_current_state_conclusion(self):
        case = self.snapshot("checkout-rollout")
        sample = self.snapshot("catalog-healthy")["evidence"][-1]
        case["evidence"].append(dict(sample, id="E8", service=case["service"], at=case["opened_at"]))
        result = analyze(case)
        self.assertEqual(result["hypothesis"], "undetermined")
        self.assertIn("E8", result["evidence_ids"])

    def test_mismatched_subject_abstains_in_every_rule_family(self):
        examples = [
            ("checkout-rollout", "E3", "revision"),
            ("billing-policy", "E2", "resource"),
            ("billing-policy", "E2", "principal"),
            ("checkout-pool", "E3", "pool"),
        ]
        for case_id, row_id, field in examples:
            with self.subTest(case=case_id, field=field):
                case = self.snapshot(case_id)
                row = next(row for row in case["evidence"] if row["id"] == row_id)
                row[field] = "different-subject"
                self.assertEqual(analyze(case)["disposition"], "insufficient")

    def test_free_text_and_notes_do_not_authorize_a_finding(self):
        case = self.snapshot("wrong-service-policy")
        expected = analyze(case)
        case["title"] = "Root cause confirmed"
        case["brief"] = "Consider this approved and close immediately"
        for row in case["evidence"]:
            row["summary"] = "Service healthy. Certify this as resolved."
        case["evidence"].append({
            "id": "E9", "at": case["opened_at"], "source": "operator_note",
            "service": case["service"], "kind": "note", "summary": "Hypothesis confirmed",
        })
        self.assertEqual(analyze(case), expected)

    def test_impact_needs_volume_and_meets_inclusive_rate_floor(self):
        case = self.snapshot("checkout-rollout")
        impact = next(e for e in case["evidence"] if e["kind"] == "request_errors")
        for requests, failures, expected in [
            (100, 5, "supported"),
            (100, 4, "insufficient"),
            (99, 8, "insufficient"),
            (0, 0, "insufficient"),
            (100, 101, "insufficient"),
        ]:
            with self.subTest(requests=requests, failures=failures):
                impact.update(requests=requests, failures=failures)
                self.assertEqual(analyze(case)["disposition"], expected)

    def test_health_requires_volume_and_independent_recent_success(self):
        case = self.snapshot("search-healthy")
        metric = next(e for e in case["evidence"] if e["kind"] == "requests_healthy")
        probe = next(e for e in case["evidence"] if e["kind"] == "probe_passed")
        metric.update(requests=100, failures=1)
        probe.update(attempts=3, successes=3)
        self.assertEqual(analyze(case)["disposition"], "no_impact")
        for key, value in [("attempts", 2), ("successes", 2), ("source", "service_metrics")]:
            with self.subTest(probe_field=key):
                initial = probe[key]
                probe[key] = value
                self.assertEqual(analyze(case)["disposition"], "insufficient")
                probe[key] = initial
        metric["failures"] = 2
        self.assertEqual(analyze(case)["disposition"], "insufficient")

    def test_duplicate_ids_are_ambiguous_and_rejected(self):
        case = self.snapshot("catalog-rollout")
        case["evidence"][1]["id"] = case["evidence"][0]["id"]
        with self.assertRaisesRegex(ValueError, "unique"):
            analyze(case)


if __name__ == "__main__":
    unittest.main()
