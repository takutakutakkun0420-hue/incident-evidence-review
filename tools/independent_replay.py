"""Report all independent cases, including mismatches, against the frozen policy."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from incident_review.core import analyze

def review():
    data = ROOT / "evals" / "independent-cases"
    expected = json.loads((data / "labels.json").read_text())
    rows = []
    for file in sorted((data / "cases").glob("*.json")):
        case = json.loads(file.read_text())
        result = analyze(case)
        actual = [result["disposition"], result["hypothesis"]]
        hypothesis = {"insufficient": "undetermined", "no_impact": "healthy"}.get(actual[0])
        semantic_pair = [actual[0], None] if hypothesis == actual[1] else actual
        rows.append({"case": case["id"], "expected": expected[case["id"]], "actual": actual,
                     "disposition_matched": actual[0] == expected[case["id"]][0],
                     "raw_pair_matched": actual == expected[case["id"]],
                     "semantic_pair_matched": semantic_pair == expected[case["id"]]})
    if len(rows) != len(expected) or {r["case"] for r in rows} != set(expected):
        raise ValueError("Label and case inventories differ")
    return {"policy_sha256": hashlib.sha256((ROOT/"incident_review/core.py").read_bytes()).hexdigest(),
            "raw_pair_matches": sum(r["raw_pair_matched"] for r in rows),
            "semantic_pair_matches": sum(r["semantic_pair_matched"] for r in rows),
            "disposition_matches": sum(r["disposition_matched"] for r in rows), "cases": len(rows), "results": rows}

if __name__ == "__main__":
    print(json.dumps(review(), indent=2))
