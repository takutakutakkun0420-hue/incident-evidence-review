"""Re-score two frozen batches of assistant drafts; no model calls or API keys."""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from incident_review.core import analyze, load_cases
from incident_review.advisory import request_packet
from score_drafts import score_file


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def replay():
    directory = ROOT / "evals/draft-sample"
    aliases = read_json(directory / "case-map.json")
    reference = read_json(ROOT / "evals/reference.json")
    cases = {c["id"]: c for c in load_cases()}
    runs = {}
    for version in ("v1", "v2"):
        rows = []
        for alias, original in aliases.items():
            case = {**cases[original], "id": alias}
            packet = read_json(directory / version / "packets" / (alias + ".json"))
            current = request_packet(case, analyze(case))
            # Only the instructions were revised between experiments.
            factual_packet = {k: v for k, v in packet.items() if k != "instructions"}
            if factual_packet != {k: v for k, v in current.items() if k != "instructions"}:
                raise ValueError(f"Archived packet contents changed for {version}/{alias}")
            if version == "v2" and current["instructions"] != packet["instructions"]:
                raise ValueError("Current instructions differ from the archived second run")
            result = score_file(directory / version / "responses" / (alias + ".json"), case, reference[original][0])
            rows.append({**result, "fixture": original})
        runs[version] = {"cases": rows, "validated": sum(r["status"] == "validated" for r in rows),
                         "reference_agreement": sum(r["agrees_with_reference"] is True for r in rows)}
    return {"runs": runs, "sample_count": len(aliases),
            "setting": "Two separate ChatGPT coding-assistant sessions, one batch of five per session.",
            "input_scope": "Only policy-selected synthetic records. Neutral aliases hide scenario names.",
            "attempts_per_case_per_version": 1,
            "interpretation": "Development sample reused after prompt revision. Held-out quality, Claude performance and production accuracy unmeasured."}


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
