"""IER-02-R1: rows received for a final action must have unique IDs in the shared citation namespace.

Citations are bare row IDs, so metrics, release and health rows share one namespace. When two
received rows carry the same ID, an ID-keyed lookup keeps one and drops the other before the
clean-window conflict check runs. The verifier must reject such a read set with the stable reason
``duplicate_observation_id`` instead of choosing a row. Unique-ID inputs keep their existing
outcomes. Synthetic rows only; the bundled one-row windows are not changed.

The loop accepts one read per source and rejects a repeated read before dispatch
(test_window_loop.test_repeated_read_rejected_before_next_dispatch), so there is no accepted
repeat-read sequence to add as a control here.
"""
import asyncio
from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

DUPLICATE = r"^duplicate_observation_id$"
CONFLICT = r"^conflicting_observation_in_window$"


def row(row_id, text):
    return {"id": row_id, "text": text}


def read(case, source, *rows):
    return {"case": case, "source": source, "rows": list(rows)}


# R29 scope: service quote-preview, workload quote-preview.
CLEAN = row("J7", "10:06:00Z edge minute: service=quote-preview requests=840 failures=0")
CLEAN_EARLIER = row("J5", "10:04:00Z edge minute: service=quote-preview requests=810 failures=0")
CLEAN_LATER = row("J9", "10:08:00Z edge minute: service=quote-preview requests=880 failures=0")
FAILING = row("J8", "10:07:00Z edge minute: service=quote-preview requests=900 failures=450")
FAILING_AS_J7 = row("J7", FAILING["text"])
OTHER_SERVICE = row("X1", "10:07:00Z edge minute: service=other-preview requests=900 failures=450")
PROBE_OK = row("U1", "10:05:00Z probe recorder: passed=3 attempts=3 target=quote-preview")
PROBE_FAILED = row("U2", "10:07:30Z probe recorder: passed=0 attempts=3 target=quote-preview")
OTHER_PROBE = row("X2", "10:07:30Z probe recorder: passed=0 attempts=3 target=other-preview")
NO_SAMPLE = row("U2", "10:05:00Z probe recorder: no sample; scheduled health probe offline for maintenance.")
PAUSED = row("D8", "10:02:00Z delivery audit: rollout paused before traffic shift; serving revision b31 "
                   "unchanged throughout the collection window.")
# R17 scope: service order-preview, workload preview-canary.
DEPLOY = row("A4", "10:02:00Z rollout log: preview-canary revision c87 moved from 0 to 10 percent traffic.")
UNREADY = row("F9", "10:04:00Z kubelet: readiness probe timed out on preview-canary revision c87, "
                    "4 pods unavailable; previous revision c86 still ready.")
IMPAIRED = row("K3", "10:06:00Z edge minute: service=order-preview requests=1200 failures=96")
EARLIER_CLEAN = row("K2", "10:03:00Z edge minute: service=order-preview requests=1100 failures=0")

CLEAN_VERDICT = {"action": "finish", "decision": "no_impact_observed",
                 "metric": {"ref": "J7", "requests": 840, "failures": 0}, "citations": ["J7", "U1"]}
MORE_EVIDENCE = {"action": "finish", "decision": "seek_more_evidence",
                 "metric": {"ref": "J7", "requests": 840, "failures": 0}, "citations": ["J7", "U2"]}
REVISION = {"action": "finish", "decision": "review_revision",
            "metric": {"ref": "K3", "requests": 1200, "failures": 96}, "citations": ["K3", "A4", "F9"]}


@unittest.skipUnless(find_spec("mcp"), "pinned MCP SDK is required for the window loop")
class DuplicateObservationIdTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from incident_review.tool_loop import validate_finish
        cls.validate = staticmethod(validate_finish)

    def rejects_duplicate(self, action, reads):
        with self.assertRaisesRegex(ValueError, DUPLICATE):
            self.validate(action, reads)

    # Clean-window verdict.

    def test_failing_row_followed_by_clean_row_with_the_same_id_is_rejected(self):
        """The reported input: J7 900/450 at 10:07, then J7 840/0 at 10:06, with a passing probe U1."""
        self.rejects_duplicate(CLEAN_VERDICT, [read("R29", "metrics", FAILING_AS_J7, CLEAN), read("R29", "health", PROBE_OK)])

    def test_reversed_order_is_rejected_for_the_duplicate_id_and_not_for_the_counters(self):
        self.rejects_duplicate(CLEAN_VERDICT, [read("R29", "metrics", CLEAN, FAILING_AS_J7), read("R29", "health", PROBE_OK)])

    def test_identical_duplicate_rows_are_rejected(self):
        self.rejects_duplicate(CLEAN_VERDICT, [read("R29", "metrics", CLEAN, dict(CLEAN)), read("R29", "health", PROBE_OK)])

    def test_duplicate_id_among_uncited_rows_is_rejected(self):
        later_clean_as_j8 = row("J8", CLEAN_LATER["text"])
        self.rejects_duplicate(CLEAN_VERDICT, [read("R29", "metrics", CLEAN, FAILING, later_clean_as_j8),
                                               read("R29", "health", PROBE_OK)])

    def test_id_shared_by_rows_from_two_sources_is_rejected(self):
        failed_probe_as_d8 = row("D8", PROBE_FAILED["text"])
        self.rejects_duplicate(CLEAN_VERDICT, [read("R29", "metrics", CLEAN), read("R29", "health", PROBE_OK, failed_probe_as_d8),
                                               read("R29", "release", PAUSED)])

    def test_out_of_scope_row_sharing_an_id_is_still_a_collision(self):
        other_service_as_j8 = row("J8", OTHER_SERVICE["text"])
        self.rejects_duplicate(CLEAN_VERDICT, [read("R29", "metrics", CLEAN, FAILING, other_service_as_j8),
                                               read("R29", "health", PROBE_OK)])

    # Unique IDs keep the existing outcomes.

    def test_unique_ids_with_clean_rows_are_accepted(self):
        self.validate(CLEAN_VERDICT, [read("R29", "metrics", CLEAN_EARLIER, CLEAN, CLEAN_LATER), read("R29", "health", PROBE_OK),
                                      read("R29", "release", PAUSED)])

    def test_unique_id_failing_row_is_rejected_for_the_conflict(self):
        for label, metrics in {"failing row first": (FAILING, CLEAN), "clean row first": (CLEAN, FAILING)}.items():
            with self.subTest(label), self.assertRaisesRegex(ValueError, CONFLICT):
                self.validate(CLEAN_VERDICT, [read("R29", "metrics", *metrics), read("R29", "health", PROBE_OK)])

    def test_unique_out_of_scope_rows_are_accepted(self):
        self.validate(CLEAN_VERDICT, [read("R29", "metrics", CLEAN, OTHER_SERVICE), read("R29", "health", PROBE_OK, OTHER_PROBE)])

    # The other final decisions pass through the same row lookup.

    def test_revision_review_with_unique_ids_is_accepted(self):
        self.validate(REVISION, [read("R17", "metrics", EARLIER_CLEAN, IMPAIRED), read("R17", "release", DEPLOY),
                                 read("R17", "health", UNREADY)])

    def test_revision_review_rejects_a_duplicate_id(self):
        clean_as_k3 = row("K3", EARLIER_CLEAN["text"])
        self.rejects_duplicate(REVISION, [read("R17", "metrics", clean_as_k3, IMPAIRED), read("R17", "release", DEPLOY),
                                          read("R17", "health", UNREADY)])

    def test_more_evidence_with_unique_ids_is_accepted(self):
        self.validate(MORE_EVIDENCE, [read("R29", "metrics", CLEAN, FAILING), read("R29", "health", NO_SAMPLE)])
        self.validate({**MORE_EVIDENCE, "metric": None, "citations": ["U2"]}, [read("R29", "health", NO_SAMPLE, PROBE_OK)])

    def test_more_evidence_rejects_a_duplicate_id(self):
        examples = {
            "metric cited": (MORE_EVIDENCE, [read("R29", "metrics", FAILING_AS_J7, CLEAN), read("R29", "health", NO_SAMPLE)]),
            "no metrics read": ({**MORE_EVIDENCE, "metric": None, "citations": ["U2"]},
                                [read("R29", "health", PROBE_FAILED, NO_SAMPLE)]),
        }
        for label, (action, reads) in examples.items():
            with self.subTest(label):
                self.rejects_duplicate(action, reads)


SERVE_SYNTHETIC_WINDOW = """\
import sys
from pathlib import Path
sys.dont_write_bytecode = True
sys.path.insert(0, {project!r})
from incident_review import window_tools
window_tools.DIRECTORY = Path(__file__).resolve().parent
window_tools.create_window_server(sys.argv[1]).run(transport="stdio")
"""


@unittest.skipUnless(find_spec("mcp"), "pinned MCP SDK is required for the window loop")
class MultiRowStdioTests(unittest.TestCase):
    """The shipped server code and stdio transport, reading a temporary multi-row R29 window.

    Only the fixture directory of the server process is redirected. The loop, the verifier and the
    server tools are the shipped ones, and the bundled windows.json is not touched.
    """
    @classmethod
    def setUpClass(cls):
        from incident_review import tool_loop
        cls.module = tool_loop

    def review(self, metrics, final):
        shipped = json.loads((self.module.DIRECTORY / "windows.json").read_text(encoding="utf-8"))["R29"]
        window = {**shipped, "observations": {**shipped["observations"], "metrics": metrics, "health": [PROBE_OK]}}
        script = [{"action": "read", "source": "metrics"}, {"action": "read", "source": "health"}, final]
        turns = []
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "windows.json").write_text(json.dumps({"R29": window}), encoding="utf-8")
            launcher = Path(folder, "serve.py")
            launcher.write_text(SERVE_SYNTHETIC_WINDOW.format(project=str(self.module.SERVER.parent)), encoding="utf-8")
            with patch.object(self.module, "SERVER", launcher):
                try:
                    asyncio.run(self.module.review("R29", lambda scope, reads, index: (script[index], None), turns))
                    outcome = "accepted"
                except ValueError as exc:
                    outcome = str(exc)
        self.assertEqual([t["observation"]["rows"] for t in turns[:-1]], [metrics, [PROBE_OK]])
        return outcome

    def test_duplicate_ids_returned_over_stdio_are_rejected(self):
        self.assertEqual(self.review([FAILING_AS_J7, CLEAN], CLEAN_VERDICT), "duplicate_observation_id")

    def test_unique_ids_returned_over_stdio_keep_their_outcomes(self):
        self.assertEqual(self.review([FAILING, CLEAN], CLEAN_VERDICT), "conflicting_observation_in_window")
        self.assertEqual(self.review([CLEAN_EARLIER, CLEAN], CLEAN_VERDICT), "accepted")


if __name__ == "__main__":
    unittest.main()
