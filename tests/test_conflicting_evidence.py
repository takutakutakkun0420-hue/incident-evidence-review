"""IER-01: a row that cannot support a decision by itself must still be visible when it contradicts one.

Expected dispositions follow the documented policy: healthy needs a recent request sample and an
independent passing probe "with no conflicting failure signal"; a supported hypothesis is withheld
when a conflicting observation exists at or after its impact sample. Scope (service, region) and the
30-minute lookback still decide which rows are considered at all. Synthetic rows only.
"""

import unittest

from incident_review.core import analyze

SERVICE, REGION, AS_OF = "demo-svc", "r1", "2026-11-03T09:42:00Z"


def row(row_id, clock, kind, source, **fields):
    return {"id": row_id, "at": f"2026-11-03T{clock}Z", "source": source,
            "service": fields.pop("service", SERVICE), "kind": kind, "summary": "synthetic", **fields}


def metric(row_id, clock, requests, failures, kind="request_errors", **fields):
    return row(row_id, clock, kind, "service_metrics", requests=requests, failures=failures, **fields)


def probe(row_id, clock, attempts, successes, **fields):
    return row(row_id, clock, "probe_passed", "synthetic_probe", attempts=attempts, successes=successes, **fields)


def review(rows):
    return analyze({"id": "syn", "title": "t", "service": SERVICE, "region": REGION,
                    "opened_at": AS_OF, "brief": "b", "evidence": rows})


HEALTHY = [metric("H1", "09:34:00", 1000, 2, kind="requests_healthy"), probe("P1", "09:35:00", 5, 5)]
CHAIN = [row("E1", "09:30:00", "revision_deployed", "deployment_audit", revision="r2"),
         row("E2", "09:33:00", "revision_unready", "kube_events", revision="r2"),
         metric("E3", "09:37:00", 1000, 80)]


class HealthyConclusionConflicts(unittest.TestCase):
    def test_uncontested_healthy_pair_is_no_impact(self):
        result = review(HEALTHY)
        self.assertEqual((result["disposition"], result["hypothesis"]), ("no_impact", "healthy"))
        self.assertEqual(result["evidence_ids"], ["H1", "P1"])

    def test_failing_rows_below_support_thresholds_block_no_impact(self):
        examples = {
            "newer 40/1000 failed, below the 5% impact floor": metric("M2", "09:41:00", 1000, 40),
            "newer 99/99 failed, below the 100-request volume": metric("M2", "09:41:00", 99, 99),
            "newer 300/1000 failed under a requests_healthy label": metric("M2", "09:41:00", 1000, 300, kind="requests_healthy"),
            "newer probe with 0 of 5 attempts passing": probe("M2", "09:41:00", 5, 0),
            "newer probe with 4 of 5 attempts passing": probe("M2", "09:41:00", 5, 4),
            # A usable failure anywhere in the lookback already blocks a healthy result
            # (inherited behaviour, see the control below); a sub-threshold one must not differ.
            "older 40/1000 failed inside the lookback": metric("M2", "09:20:00", 1000, 40),
        }
        for label, conflict in examples.items():
            with self.subTest(label):
                result = review([*HEALTHY, conflict])
                self.assertEqual((result["disposition"], result["hypothesis"]), ("insufficient", "undetermined"))
                self.assertIn("M2", result["evidence_ids"])
                self.assertIn("no conflicting failure signal", result["rationale"])

    def test_inherited_usable_failure_controls_still_block_in_either_order(self):
        for clock in ("09:41:00", "09:20:00"):
            with self.subTest(clock=clock):
                result = review([*HEALTHY, metric("M2", clock, 1000, 50)])
                self.assertEqual(result["disposition"], "insufficient")
                self.assertIn("M2", result["evidence_ids"])

    def test_failure_rate_uses_the_documented_one_percent_healthy_bound(self):
        # 10/1000 is exactly 1%: inside the healthy bound, so it is not a failure signal.
        self.assertEqual(review([*HEALTHY, metric("M2", "09:41:00", 1000, 10)])["disposition"], "no_impact")
        self.assertEqual(review([*HEALTHY, metric("M2", "09:41:00", 1000, 11)])["disposition"], "insufficient")

    def test_rows_outside_scope_or_time_and_malformed_rows_are_not_conflicts(self):
        failing = metric("M2", "09:41:00", 99, 99)
        controls = {
            "31 minutes old, outside the lookback": metric("M2", "09:11:00", 99, 99),
            "one second after the as-of time": metric("M2", "09:42:01", 99, 99),
            "another service": {**failing, "service": "other-svc"},
            "another region": {**failing, "region": "r2"},
            "failing probe in another region": probe("M2", "09:41:00", 5, 0, region="r2"),
            "untrusted source label": {**failing, "source": "operator_note"},
            "failures exceed requests": metric("M2", "09:41:00", 10, 11),
            "boolean counter": metric("M2", "09:41:00", 99, True),
            "probe successes exceed attempts": probe("M2", "09:41:00", 3, 5),
            "low-volume clean sample": metric("M2", "09:41:00", 50, 0, kind="requests_healthy"),
            "free-text note": row("M2", "09:41:00", "note", "operator_note"),
        }
        expected = review(HEALTHY)
        for label, distractor in controls.items():
            with self.subTest(label):
                self.assertEqual(review([*HEALTHY, distractor]), expected)

    def test_lookback_boundary_is_inclusive_for_conflicts(self):
        self.assertEqual(review([*HEALTHY, metric("M2", "09:12:00", 99, 99)])["disposition"], "insufficient")
        self.assertEqual(review([*HEALTHY, metric("M2", "09:11:59", 99, 99)])["disposition"], "no_impact")
        self.assertEqual(review([*HEALTHY, metric("M2", "09:42:00", 99, 99)])["disposition"], "insufficient")

    def test_conflict_alone_is_reported_without_claiming_a_cause(self):
        result = review([metric("M2", "09:41:00", 99, 99)])
        self.assertEqual((result["disposition"], result["hypothesis"]), ("insufficient", "undetermined"))
        self.assertEqual(result["evidence_ids"], ["M2"])
        self.assertNotIn("no in-scope, timely measurement", result["rationale"])
        self.assertNotIn("Change records alone", result["rationale"])


class SupportedConclusionConflicts(unittest.TestCase):
    def test_uncontested_chain_is_supported(self):
        result = review(CHAIN)
        self.assertEqual((result["disposition"], result["hypothesis"]), ("supported", "rollout_regression"))
        self.assertEqual(result["evidence_ids"], ["E1", "E2", "E3"])

    def test_inherited_later_usable_healthy_sample_withholds_the_hypothesis(self):
        result = review([*CHAIN, metric("E4", "09:40:00", 1000, 0, kind="requests_healthy")])
        self.assertEqual(result["disposition"], "insufficient")
        self.assertEqual(result["evidence_ids"], ["E1", "E2", "E3", "E4"])

    def test_later_recovery_rows_below_support_thresholds_withhold_the_hypothesis(self):
        examples = {
            "clean 0/90 sample, below the 100-request volume": metric("E4", "09:40:00", 90, 0, kind="requests_healthy"),
            "passing 5/5 probe without a request sample": probe("E4", "09:40:00", 5, 5),
            "passing 2/2 probe, below three attempts": probe("E4", "09:40:00", 2, 2),
            "clean low-volume sample at the same instant as impact": metric("E4", "09:37:00", 90, 0, kind="requests_healthy"),
        }
        for label, recovery in examples.items():
            with self.subTest(label):
                result = review([*CHAIN, recovery])
                self.assertEqual((result["disposition"], result["hypothesis"]), ("insufficient", "undetermined"))
                self.assertEqual(result["evidence_ids"], ["E1", "E2", "E3", "E4"])

    def test_recovery_rows_before_impact_or_outside_scope_do_not_change_the_decision(self):
        recovery = metric("E4", "09:40:00", 90, 0, kind="requests_healthy")
        controls = {
            "one second before the impact sample": metric("E4", "09:36:59", 90, 0, kind="requests_healthy"),
            "probe before the impact sample": probe("E4", "09:36:00", 5, 5),
            "another service": {**recovery, "service": "other-svc"},
            "another region": {**recovery, "region": "r2"},
            "after the as-of time": metric("E4", "09:42:01", 90, 0, kind="requests_healthy"),
            "passing probe in another region": probe("E4", "09:40:00", 5, 5, region="r2"),
            "untrusted source label": {**recovery, "source": "operator_note"},
            "later failing low-volume sample agrees with impact": metric("E4", "09:40:00", 99, 99),
        }
        expected = review(CHAIN)
        for label, distractor in controls.items():
            with self.subTest(label):
                self.assertEqual(review([*CHAIN, distractor]), expected)


if __name__ == "__main__":
    unittest.main()
