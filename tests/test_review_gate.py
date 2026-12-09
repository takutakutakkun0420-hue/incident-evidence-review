import base64
import copy
import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from incident_review.core import load_cases
from review_gate.receipts import AUDIENCE, ReceiptStore, encode, proposal


class ReviewGateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "review.sqlite"
        self.key = Ed25519PrivateKey.generate()
        self.store = ReceiptStore(self.path, {"reviewer": self.key.public_key()})
        self.cases = {case["id"]: case for case in load_cases()}
        self.case = self.cases["checkout-rollout"]
        self.body = {"key_id": "reviewer", "aud": AUDIENCE, "iat": 100, "exp": 150,
                     "nonce": "ab" * 16, "proposal": proposal(self.case)}

    def sign(self, body, key=None):
        return base64.b64encode((key or self.key).sign(encode(body))).decode()

    def submit(self, body, *, now=110, case=None):
        return self.store.record(body, self.sign(body), case=case or self.case, now=now)

    def test_concurrent_delivery(self):
        with ThreadPoolExecutor(max_workers=8) as executor:
            outcomes = list(executor.map(lambda _: self.submit(self.body), range(8)))
        self.assertCountEqual(outcomes, ["recorded"] + ["already_recorded"] * 7)
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit").fetchone()[0], 8)
            self.assertEqual(conn.execute("SELECT DISTINCT case_id FROM audit").fetchall(), [(self.case["id"],)])
            self.assertEqual(conn.execute("SELECT COUNT(DISTINCT body_sha256) FROM audit").fetchone()[0], 1)

    def test_key_id_reuse_with_changed_request(self):
        self.assertEqual(self.submit(self.body), "recorded")
        self.assertEqual(self.submit({**self.body, "exp": 151}), "nonce_conflict")

    def test_signer_and_signature(self):
        bogus = self.sign(self.body, Ed25519PrivateKey.generate())
        for sig in [bogus, "bad"]:
            self.assertEqual(self.store.record(self.body, sig, case=self.case, now=110), "invalid_signature")
        self.assertEqual(self.submit({**self.body, "key_id": "other"}), "unknown_signer")

    def test_expiration_audience_and_nonce(self):
        for now in [99, 150]:
            self.assertEqual(self.submit(self.body, now=now), "invalid_time_window")
        for changed, expected in [({"exp": 401}, "invalid_time_window"),
                                  ({"aud": "other"}, "wrong_audience"),
                                  ({"nonce": "xyz"}, "invalid_nonce"),
                                  ({"extra": "data"}, "invalid_body")]:
            self.assertEqual(self.submit({**self.body, **changed}), expected)

    def test_current_evidence_and_disposition(self):
        changed = copy.deepcopy(self.case)
        changed["title"] = "Updated case"
        self.assertEqual(self.submit(self.body, case=changed), "proposal_mismatch")
        self.assertEqual(self.submit(self.body, case=self.cases["mixed-signals"]), "no_supported_proposal")

    def test_archived_artifact_is_the_demo_outcome_summary_and_is_described_as_such(self):
        # CEM-04: the artifact records verification outcomes. It is not a signed receipt.
        from review_gate.__main__ import demonstrate
        root = Path(__file__).resolve().parents[1]
        archived = json.loads((root / "artifacts/review-receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(archived, demonstrate())
        self.assertEqual(set(archived), {"scope", "outcomes", "stored_work_items", "audit_events"})
        self.assertFalse({"signature", "nonce", "key_id", "proposal", "iat", "exp"} & set(archived))
        link = next(line for line in (root / "README.md").read_text(encoding="utf-8").splitlines()
                    if "artifacts/review-receipt.json" in line)
        self.assertNotIn("[Example receipt]", link)
        self.assertIn("outcome", link)

    def test_valid_signer_cannot_expand_action(self):
        changed = {**self.body, "proposal": {**self.body["proposal"], "action": "another_action"}}
        self.assertEqual(self.submit(changed), "proposal_mismatch")
