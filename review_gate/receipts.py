"""A local work item recorder, provisioned with reviewer public keys."""
from __future__ import annotations
import base64
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from incident_review.core import analyze

AUDIENCE = "incident-review/local-follow-up/v1"
ACTIONS = {"rollout_regression": "review_revision_health", "identity_denial": "review_effective_binding",
           "pool_exhaustion": "review_pool_occupancy"}


def encode(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")


def proposal(case: dict) -> dict:
    decision = analyze(case)
    if decision["disposition"] != "supported" or decision["hypothesis"] not in ACTIONS:
        raise ValueError("no_supported_proposal")
    # New evidence, including a competing signal, invalidates the snapshot binding.
    snapshot = hashlib.sha256(encode({"case": case, "decision": decision})).hexdigest()
    return {"case_id": case["id"], "service": case["service"], "region": case["region"],
            "action": ACTIONS[decision["hypothesis"]], "snapshot_sha256": snapshot}


class ReceiptStore:
    def __init__(self, path: Path, trusted_keys: dict[str, Ed25519PublicKey]):
        self.path = path
        self.keys = dict(trusted_keys)
        with closing(sqlite3.connect(path)) as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS items (
                    key_id TEXT NOT NULL, nonce TEXT NOT NULL, digest TEXT NOT NULL,
                    case_id TEXT NOT NULL, action TEXT NOT NULL, accepted_at INTEGER NOT NULL,
                    PRIMARY KEY(key_id, nonce));
                CREATE TABLE IF NOT EXISTS audit (
                    seq INTEGER PRIMARY KEY, observed_at INTEGER NOT NULL, result TEXT NOT NULL);
            """)
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                columns = {row[1] for row in conn.execute("PRAGMA table_info(audit)")}
                if "case_id" not in columns:
                    conn.execute("ALTER TABLE audit ADD COLUMN case_id TEXT")
                if "body_sha256" not in columns:
                    conn.execute("ALTER TABLE audit ADD COLUMN body_sha256 TEXT")

    def _reject_reason(self, body: dict, signature: str, case: dict, now: int) -> str | None:
        if not isinstance(body, dict) or set(body) != {"key_id", "aud", "iat", "exp", "nonce", "proposal"}:
            return "invalid_body"
        kid = body["key_id"]
        if not isinstance(kid, str) or kid not in self.keys:
            return "unknown_signer"
        if not isinstance(signature, str) or len(signature) != 88:
            return "invalid_signature"
        try:
            self.keys[kid].verify(base64.b64decode(signature, validate=True), encode(body))
        except (InvalidSignature, TypeError, ValueError, OverflowError):
            return "invalid_signature"
        if body["aud"] != AUDIENCE:
            return "wrong_audience"
        issued, expiry = body["iat"], body["exp"]
        if type(issued) is not int or type(expiry) is not int or not (issued <= now < expiry and expiry-issued <= 300):
            return "invalid_time_window"
        if not isinstance(body["nonce"], str) or not re.fullmatch("[0-9a-f]{32}", body["nonce"]):
            return "invalid_nonce"
        try:
            expected = proposal(case)
        except ValueError:
            return "no_supported_proposal"
        return None if expected == body["proposal"] else "proposal_mismatch"

    def record(self, body: dict, signature: str, *, case: dict, now: int) -> str:
        """case and now are resolved by the trusted local consumer."""
        reason = self._reject_reason(body, signature, case, now)
        try:
            digest = hashlib.sha256(encode(body)).hexdigest()
        except (TypeError, ValueError, OverflowError):
            digest = None
        with closing(sqlite3.connect(self.path, timeout=8)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            if reason is None:
                key = (body["key_id"], body["nonce"])
                prior = conn.execute("SELECT digest FROM items WHERE key_id=? AND nonce=?", key).fetchone()
                if prior:
                    reason = "already_recorded" if prior[0] == digest else "nonce_conflict"
                else:
                    conn.execute("INSERT INTO items VALUES (?,?,?,?,?,?)",
                                 (*key, digest, case["id"], body["proposal"]["action"], now))
                    reason = "recorded"
            conn.execute("INSERT INTO audit(observed_at,result,case_id,body_sha256) VALUES (?,?,?,?)",
                         (now, reason, case["id"], digest))
            return reason
