"""IER-02: a clean-window verdict is checked against every row already read, not only the cited rows.

The bundled windows carry one row per source. These tests pass multi-row reads for the bundled
R29 and R17 scopes straight to the final-action verifier. Expected outcomes follow
docs/WINDOW-REVIEW.md: a clean-window conclusion needs observed traffic with zero failures and a
fully passing probe on the same service. Synthetic rows only.
"""
from importlib.util import find_spec
import unittest


def row(row_id, text):
    return {"id": row_id, "text": text}


def read(case, source, *rows):
    return {"case": case, "source": source, "rows": list(rows)}


CLEAN = row("J7", "10:06:00Z edge minute: service=quote-preview requests=840 failures=0")
CLEAN_EARLIER = row("J5", "10:04:00Z edge minute: service=quote-preview requests=810 failures=0")
FAILING_NEWER = row("J8", "10:07:00Z edge minute: service=quote-preview requests=900 failures=450")
FAILING_OLDER = row("J6", "10:05:00Z edge minute: service=quote-preview requests=900 failures=450")
ONE_FAILURE = row("J8", "10:07:00Z edge minute: service=quote-preview requests=900 failures=1")
PROBE_OK = row("U1", "10:05:00Z probe recorder: passed=3 attempts=3 target=quote-preview")
PROBE_FAILED = row("U2", "10:07:30Z probe recorder: passed=0 attempts=3 target=quote-preview")
PROBE_PARTIAL = row("U2", "10:07:30Z probe recorder: passed=2 attempts=3 target=quote-preview")
UNREADY = row("U3", "10:07:40Z kubelet: readiness probe timed out on quote-preview revision b32, "
                    "4 pods unavailable; previous revision b31 still ready.")
PAUSED = row("D8", "10:02:00Z delivery audit: rollout paused before traffic shift; serving revision b31 "
                   "unchanged throughout the collection window.")
OTHER_METRIC = row("X1", "10:07:00Z edge minute: service=other-preview requests=900 failures=450")
OTHER_PROBE = row("X2", "10:07:30Z probe recorder: passed=0 attempts=3 target=other-preview")
OTHER_UNREADY = row("X3", "10:07:40Z kubelet: readiness probe timed out on other-workload revision z9, "
                          "4 pods unavailable; previous revision z8 still ready.")
NO_SAMPLE = row("X4", "10:07:45Z probe recorder: no sample; scheduled health probe offline for maintenance.")
NO_ATTEMPTS = row("X5", "10:07:50Z probe recorder: passed=0 attempts=0 target=quote-preview")
NO_TRAFFIC = row("X6", "10:07:00Z edge minute: service=quote-preview requests=0 failures=0")
READY_AGAIN = row("X7", "10:07:40Z kubelet: readiness probe timed out on quote-preview revision b32, "
                        "0 pods unavailable; previous revision b31 still ready.")


def clean_verdict(*citations):
    return {"action": "finish", "decision": "no_impact_observed",
            "metric": {"ref": "J7", "requests": 840, "failures": 0}, "citations": list(citations)}


@unittest.skipUnless(find_spec("mcp"), "pinned MCP SDK is required for the window loop")
class WindowConflictTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from incident_review.tool_loop import validate_finish
        cls.validate = staticmethod(validate_finish)

    def test_uncontested_multi_row_support_is_accepted_without_citing_every_row(self):
        self.validate(clean_verdict("J7", "U1"),
                      [read("R29", "metrics", CLEAN_EARLIER, CLEAN), read("R29", "health", PROBE_OK),
                       read("R29", "release", PAUSED)])

    def test_favorable_only_citations_cannot_hide_conflicting_rows_already_read(self):
        examples = {
            "newer failing metric row": [read("R29", "metrics", CLEAN, FAILING_NEWER), read("R29", "health", PROBE_OK)],
            "older failing metric row": [read("R29", "metrics", FAILING_OLDER, CLEAN), read("R29", "health", PROBE_OK)],
            "single failed request in another minute": [read("R29", "metrics", CLEAN, ONE_FAILURE), read("R29", "health", PROBE_OK)],
            "failed probe on the same target": [read("R29", "metrics", CLEAN), read("R29", "health", PROBE_OK, PROBE_FAILED)],
            "partly failed probe on the same target": [read("R29", "metrics", CLEAN), read("R29", "health", PROBE_OK, PROBE_PARTIAL)],
            "readiness failure on the window workload": [read("R29", "metrics", CLEAN), read("R29", "health", PROBE_OK, UNREADY)],
        }
        for label, reads in examples.items():
            with self.subTest(label), self.assertRaisesRegex(ValueError, "conflicting_observation"):
                self.validate(clean_verdict("J7", "U1"), reads)

    def test_citing_the_conflicting_rows_does_not_make_the_window_clean(self):
        reads = [read("R29", "metrics", CLEAN, FAILING_NEWER), read("R29", "health", PROBE_OK, PROBE_FAILED, UNREADY)]
        with self.assertRaisesRegex(ValueError, "conflicting_observation"):
            self.validate(clean_verdict("J7", "U1", "J8", "U2", "U3"), reads)

    def test_rows_outside_the_window_scope_or_without_an_observation_are_not_conflicts(self):
        reads = [read("R29", "metrics", CLEAN, OTHER_METRIC, NO_TRAFFIC),
                 read("R29", "health", PROBE_OK, OTHER_PROBE, OTHER_UNREADY, NO_SAMPLE, NO_ATTEMPTS, READY_AGAIN)]
        self.validate(clean_verdict("J7", "U1"), reads)
        self.validate(clean_verdict("J7", "U1", "X1", "X2", "X3"), reads)

    def test_a_missing_probe_is_still_reported_as_missing(self):
        reads = [read("R29", "metrics", CLEAN_EARLIER, CLEAN), read("R29", "health", NO_SAMPLE)]
        with self.assertRaisesRegex(ValueError, "passing_probe"):
            self.validate(clean_verdict("J7", "X4"), reads)

    def test_investigation_decisions_remain_available_when_conflicts_are_present(self):
        reads = [read("R29", "metrics", CLEAN, FAILING_NEWER), read("R29", "health", PROBE_OK, PROBE_FAILED)]
        self.validate({**clean_verdict("J7", "U1"), "decision": "seek_more_evidence"}, reads)

    def test_revision_review_is_preserved_beside_an_earlier_clean_minute(self):
        deploy = row("A4", "10:02:00Z rollout log: preview-canary revision c87 moved from 0 to 10 percent traffic.")
        unready = row("F9", "10:04:00Z kubelet: readiness probe timed out on preview-canary revision c87, "
                            "4 pods unavailable; previous revision c86 still ready.")
        impaired = row("K3", "10:06:00Z edge minute: service=order-preview requests=1200 failures=96")
        earlier = row("K2", "10:03:00Z edge minute: service=order-preview requests=1100 failures=0")
        self.validate({"action": "finish", "decision": "review_revision",
                       "metric": {"ref": "K3", "requests": 1200, "failures": 96}, "citations": ["K3", "A4", "F9"]},
                      [read("R17", "metrics", earlier, impaired), read("R17", "release", deploy), read("R17", "health", unready)])


if __name__ == "__main__":
    unittest.main()
