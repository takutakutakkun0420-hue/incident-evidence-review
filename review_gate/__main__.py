"""Demonstrate an external signer and public-key-only recorder on a disposable snapshot."""
import base64
from contextlib import closing
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
import time
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from incident_review.core import load_cases
from .receipts import AUDIENCE, ReceiptStore, encode, proposal


def demonstrate():
    cases = {c["id"]: c for c in load_cases()}
    key = Ed25519PrivateKey.generate()
    case = cases["checkout-rollout"]
    now = int(time.time())
    body = {"key_id":"demo-reviewer", "aud":AUDIENCE, "iat":now, "exp":now+120,
            "nonce":secrets.token_hex(16), "proposal":proposal(case)}
    signature = base64.b64encode(key.sign(encode(body))).decode("ascii")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)/"demo.sqlite"
        store = ReceiptStore(path, {"demo-reviewer":key.public_key()})
        trials = [("signed",case,now),("retry",case,now),("expired",case,now+120),
                  ("changed_case",cases["catalog-rollout"],now),("ambiguous",cases["mixed-signals"],now)]
        outcomes = {label:store.record(body,signature,case=snapshot,now=instant) for label,snapshot,instant in trials}
        with closing(sqlite3.connect(path)) as conn:
            count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
            audited = conn.execute("SELECT COUNT(*) FROM audit").fetchone()[0]
    return {"scope":"local review receipt simulation, disposable keys, no cloud operation",
            "outcomes":outcomes,"stored_work_items":count,"audit_events":audited}


if __name__ == "__main__":
    print(json.dumps(demonstrate(),indent=2))
