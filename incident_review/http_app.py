"""Loopback preview exposing a fixed allowlist of public synthetic content."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .core import analyze, load_cases

ROOT = Path(__file__).resolve().parent.parent


def archived_drafts() -> dict:
    """Attach recorded assistant notes to their original case for inspection."""
    report_path = ROOT / "artifacts/draft-sample-results.json"
    if not report_path.exists():
        return {}
    runs = json.loads(report_path.read_text(encoding="utf-8"))["runs"]
    audits = {}
    for version in ("v1", "v2"):
        for row in runs[version]["cases"]:
            path = ROOT / "evals/draft-sample" / version / "responses" / (row["case_id"] + ".json")
            draft = json.loads(path.read_text(encoding="utf-8"))
            audits.setdefault(row["fixture"], {})[version] = {
                "disposition": draft["disposition"], "accepted": row["status"] == "validated",
                "review_question": draft["review_question"], "observations": draft["observations"],
            }
    return audits


def dataset() -> dict:
    entries = []
    audits = archived_drafts()
    for case in load_cases():
        # Precompute the small leave-one-out table for the self-contained demo.
        # Browser and local API share the exact same Python policy.
        alternatives = {
            row["id"]: analyze({**case, "evidence": [r for r in case["evidence"] if r["id"] != row["id"]]})
            for row in case["evidence"]
        }
        entry = {"case": case, "analysis": analyze(case), "counterfactuals": alternatives}
        if case["id"] in audits:
            entry["draft_audit"] = audits[case["id"]]
        entries.append(entry)
    return {"cases": entries}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        assets = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
                  "/styles.css": ("styles.css", "text/css"), "/app.js": ("app.js", "text/javascript")}
        if path == "/api/cases":
            content = json.dumps(dataset(), ensure_ascii=False).encode("utf-8")
            media_type = "application/json"
        elif path in assets:
            filename, media_type = assets[path]
            content = (ROOT / "web" / filename).read_bytes()
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", media_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)


def serve(port: int) -> None:
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"Incident Evidence Review: http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()
