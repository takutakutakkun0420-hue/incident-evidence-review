"""CEM-01: decisions immediately before, on and after each time, numerical and scope boundary.

Expected decisions come from README.md "Architecture and responsibility": observations within the
past 30 minutes, a sequence within 15 minutes, a final impact no older than 10 minutes (each
inclusive at the exact limit), impact of at least 5% failed requests across at least 100 requests,
and a healthy result from a recent request sample plus a successful probe, all in the same service
and region. The pool occupancy rule is stated only in incident_review/core.py and is pinned here as
implemented. Synthetic rows only. These are authored rule checks, not a model evaluation.
"""

import unittest
from datetime import datetime, timedelta, timezone

from incident_review.core import analyze

SERVICE, REGION = "demo-svc", "r1"
AS_OF = datetime(2026, 11, 3, 9, 42, tzinfo=timezone.utc)


def row(row_id, age, kind, source, **fields):
    """age is seconds before the as-of time; negative values are after it."""
    return {"id": row_id, "at": (AS_OF - timedelta(seconds=age)).isoformat(), "source": source,
            "service": fields.pop("service", SERVICE), "kind": kind, "summary": "synthetic", **fields}


def errors(row_id, age, requests=1000, failures=80, **fields):
    return row(row_id, age, "request_errors", "service_metrics", requests=requests, failures=failures, **fields)


def healthy(row_id, age, requests=1000, failures=0, **fields):
    return row(row_id, age, "requests_healthy", "service_metrics", requests=requests, failures=failures, **fields)


def probe(row_id, age, attempts=5, successes=5, **fields):
    return row(row_id, age, "probe_passed", "synthetic_probe", attempts=attempts, successes=successes, **fields)


def rollout(opened, unready, impact, **impact_fields):
    return [row("E1", opened, "revision_deployed", "deployment_audit", revision="r2"),
            row("E2", unready, "revision_unready", "kube_events", revision="r2"),
            errors("E3", impact, **impact_fields)]


def pool(in_use, capacity, waiters):
    return [row("E1", 600, "pool_saturated", "pool_metrics", pool="writer", in_use=in_use, capacity=capacity, waiters=waiters),
            row("E2", 480, "acquire_timeout", "application_log", pool="writer"),
            errors("E3", 300)]


def disposition(rows):
    return analyze({"id": "syn", "title": "t", "service": SERVICE, "region": REGION,
                    "opened_at": AS_OF.isoformat(), "brief": "b", "evidence": rows})["disposition"]


MINUTE = 60


class TimeBoundaries(unittest.TestCase):
    def test_lookback_is_thirty_minutes_inclusive(self):
        pair = [healthy("H1", 5 * MINUTE), probe("P1", 4 * MINUTE)]
        self.assertEqual(disposition(pair), "no_impact")
        for age, expected in [(30 * MINUTE - 1, "insufficient"), (30 * MINUTE, "insufficient"), (30 * MINUTE + 1, "no_impact")]:
            with self.subTest(failure_age_seconds=age):
                self.assertEqual(disposition([*pair, errors("M1", age)]), expected)

    def test_rows_after_the_as_of_time_are_not_observed(self):
        pair = [healthy("H1", 5 * MINUTE), probe("P1", 4 * MINUTE)]
        for age, expected in [(1, "insufficient"), (0, "insufficient"), (-1, "no_impact")]:
            with self.subTest(failure_age_seconds=age):
                self.assertEqual(disposition([*pair, errors("M1", age)]), expected)
        for age, expected in [(1, "supported"), (0, "supported"), (-1, "insufficient")]:
            with self.subTest(impact_age_seconds=age):
                self.assertEqual(disposition(rollout(10 * MINUTE, 5 * MINUTE, age)), expected)

    def test_sequence_span_is_fifteen_minutes_inclusive(self):
        for opened, expected in [(20 * MINUTE - 1, "supported"), (20 * MINUTE, "supported"), (20 * MINUTE + 1, "insufficient")]:
            with self.subTest(opened_age_seconds=opened):
                self.assertEqual(disposition(rollout(opened, 10 * MINUTE, 5 * MINUTE)), expected)

    def test_final_impact_age_is_ten_minutes_inclusive(self):
        for impact, expected in [(10 * MINUTE - 1, "supported"), (10 * MINUTE, "supported"), (10 * MINUTE + 1, "insufficient")]:
            with self.subTest(impact_age_seconds=impact):
                self.assertEqual(disposition(rollout(18 * MINUTE, 14 * MINUTE, impact)), expected)

    def test_sequence_order_is_strict_at_both_steps(self):
        self.assertEqual(disposition(rollout(10 * MINUTE, 8 * MINUTE, 5 * MINUTE)), "supported")
        self.assertEqual(disposition(rollout(8 * MINUTE, 8 * MINUTE, 5 * MINUTE)), "insufficient")
        self.assertEqual(disposition(rollout(10 * MINUTE, 5 * MINUTE, 5 * MINUTE)), "insufficient")
        self.assertEqual(disposition(rollout(10 * MINUTE, 4 * MINUTE, 5 * MINUTE)), "insufficient")

    def test_healthy_pair_needs_both_samples_within_ten_minutes_inclusive(self):
        for metric_age, probe_age, expected in [
            (10 * MINUTE, 10 * MINUTE, "no_impact"),
            (10 * MINUTE + 1, 1 * MINUTE, "insufficient"),
            (1 * MINUTE, 10 * MINUTE + 1, "insufficient"),
        ]:
            with self.subTest(metric_age=metric_age, probe_age=probe_age):
                self.assertEqual(disposition([healthy("H1", metric_age), probe("P1", probe_age)]), expected)

    def test_healthy_sample_conflicts_from_the_impact_instant_onward(self):
        chain = rollout(10 * MINUTE, 8 * MINUTE, 5 * MINUTE)
        for age, expected in [(5 * MINUTE + 1, "supported"), (5 * MINUTE, "insufficient"), (5 * MINUTE - 1, "insufficient")]:
            with self.subTest(healthy_age_seconds=age):
                self.assertEqual(disposition([*chain, healthy("H1", age)]), expected)


class NumericalBoundaries(unittest.TestCase):
    def test_impact_needs_one_hundred_requests_and_five_percent_inclusive(self):
        for requests, failures, expected in [
            (99, 99, "insufficient"), (100, 5, "supported"), (101, 6, "supported"),
            (1000, 49, "insufficient"), (1000, 50, "supported"), (1000, 51, "supported"),
            (100, 100, "supported"), (100, 101, "insufficient"),
        ]:
            with self.subTest(requests=requests, failures=failures):
                self.assertEqual(disposition(rollout(10 * MINUTE, 8 * MINUTE, 5 * MINUTE, requests=requests, failures=failures)), expected)

    def test_healthy_sample_needs_one_hundred_requests_and_at_most_one_percent(self):
        for requests, failures, expected in [
            (99, 0, "insufficient"), (100, 0, "no_impact"), (100, 1, "no_impact"), (100, 2, "insufficient"),
            (1000, 9, "no_impact"), (1000, 10, "no_impact"), (1000, 11, "insufficient"),
        ]:
            with self.subTest(requests=requests, failures=failures):
                rows = [healthy("H1", 5 * MINUTE, requests=requests, failures=failures), probe("P1", 4 * MINUTE)]
                self.assertEqual(disposition(rows), expected)

    def test_probe_needs_three_attempts_all_passing(self):
        for attempts, successes, expected in [
            (2, 2, "insufficient"), (3, 3, "no_impact"), (4, 4, "no_impact"),
            (3, 2, "insufficient"), (3, 4, "insufficient"), (0, 0, "insufficient"),
        ]:
            with self.subTest(attempts=attempts, successes=successes):
                rows = [healthy("H1", 5 * MINUTE), probe("P1", 4 * MINUTE, attempts=attempts, successes=successes)]
                self.assertEqual(disposition(rows), expected)

    def test_pool_saturation_rule_as_implemented(self):
        # 95% occupancy inclusive, never above capacity, and at least one waiting client.
        for in_use, capacity, waiters, expected in [
            (94, 100, 3, "insufficient"), (95, 100, 3, "supported"), (100, 100, 3, "supported"),
            (101, 100, 3, "insufficient"), (95, 100, 0, "insufficient"), (95, 100, 1, "supported"),
            (0, 0, 3, "insufficient"),
        ]:
            with self.subTest(in_use=in_use, capacity=capacity, waiters=waiters):
                self.assertEqual(disposition(pool(in_use, capacity, waiters)), expected)


class ScopeBoundaries(unittest.TestCase):
    def test_each_required_row_must_be_in_the_case_service_and_region(self):
        chain = rollout(10 * MINUTE, 8 * MINUTE, 5 * MINUTE)
        self.assertEqual(disposition(chain), "supported")
        self.assertEqual(disposition([{**r, "region": REGION} for r in chain]), "supported")
        for index in range(3):
            for field, value in [("service", "other-svc"), ("region", "r2")]:
                with self.subTest(row=chain[index]["id"], field=field):
                    moved = [{**r, field: value} if i == index else r for i, r in enumerate(chain)]
                    self.assertEqual(disposition(moved), "insufficient")

    def test_out_of_scope_rows_cannot_complete_or_block_a_decision(self):
        chain = rollout(10 * MINUTE, 8 * MINUTE, 5 * MINUTE)
        pair = [healthy("H1", 5 * MINUTE), probe("P1", 4 * MINUTE)]
        for field, value in [("service", "other-svc"), ("region", "r2")]:
            with self.subTest(field=field):
                self.assertEqual(disposition([{**r, field: value} for r in chain]), "insufficient")
                self.assertEqual(disposition([{**r, field: value} for r in pair]), "insufficient")
                self.assertEqual(disposition([*pair, {**errors("M1", 60), field: value}]), "no_impact")
                self.assertEqual(disposition([*chain, {**healthy("H1", 60), field: value}]), "supported")


if __name__ == "__main__":
    unittest.main()
