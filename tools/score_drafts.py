"""Score one directory of saved model drafts; never invokes a provider."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from incident_review.advisory import DISPOSITIONS, MAX_RESPONSE_BYTES, parse_draft, validate_draft
from incident_review.core import analyze, load_cases


def score_file(path, case, expected):
    case_id = case["id"]
    row = {"case_id": case_id, "reference_disposition": expected, "candidate_disposition": None,
           "agrees_with_reference": None, "structurally_valid": False}
    if path.is_symlink():
        return {**row, "status": "invalid_file", "reason": "expected a regular file"}
    if not path.exists():
        return {**row, "status": "missing"}
    if not path.is_file():
        return {**row, "status": "invalid_file", "reason": "expected a regular file"}
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_RESPONSE_BYTES + 1)
        draft = parse_draft(raw)
    except (OSError, ValueError):
        return {**row, "status": "malformed", "reason": "unreadable, invalid, or oversized JSON object"}
    if draft.get("case_id") != case_id:
        return {**row, "status": "wrong_case", "reason": "case_id does not match the fixture"}
    candidate = draft.get("disposition")
    if candidate not in DISPOSITIONS:
        return {**row, "status": "invalid_draft", "reason": "missing or unknown disposition"}
    row.update(candidate_disposition=candidate, agrees_with_reference=candidate == expected)
    analysis = analyze(case)
    if candidate != analysis["disposition"]:
        return {**row, "status": "policy_conflict", "reason": "candidate disagrees with local disposition"}
    try:
        validate_draft(case, analysis, draft)
    except ValueError as error:
        return {**row, "status": "invalid_draft", "reason": str(error)}
    row["structurally_valid"] = True
    if not row["agrees_with_reference"]:
        return {**row, "status": "reference_disagreement"}
    return {**row, "status": "validated"}


def ratio(count, total):
    return {"count": count, "out_of": total, "rate": count / total if total else None}


def score_directory(directory):
    directory = Path(directory)
    if not directory.is_dir():
        raise ValueError("the drafts path must be an existing directory")
    cases = load_cases()
    labels = json.loads((ROOT / "evals/reference.json").read_text(encoding="utf-8"))
    if not cases or set(labels) != {case["id"] for case in cases}:
        raise ValueError("fixture IDs and reference IDs must match exactly")
    rows = [score_file(directory / f"{case['id']}.json", case, labels[case["id"]][0]) for case in cases]
    supplied = sum(row["status"] != "missing" for row in rows)
    accepted = sum(row["status"] == "validated" for row in rows)
    comparable = [row for row in rows if row["agrees_with_reference"] is not None]
    agreement = sum(row["agrees_with_reference"] for row in comparable)
    expected_names = {f"{case_id}.json" for case_id in labels}
    return {
        "scope": "Saved drafts on synthetic, policy-selected evidence. No provider calls.",
        "semantic_faithfulness": "Requires human review of each interpretation against its cited row.",
        "coverage": ratio(supplied, len(rows)),
        "accepted_among_supplied": ratio(accepted, supplied),
        "accepted_across_suite": ratio(accepted, len(rows)),
        "reference_agreement_among_comparable": ratio(agreement, len(comparable)),
        "ignored_json_file_count": sum(path.name not in expected_names for path in directory.glob("*.json")),
        "passed": accepted == len(rows),
        "cases": rows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drafts", type=Path, required=True, help="directory containing <case-id>.json files")
    args = parser.parse_args(argv)
    try:
        report = score_directory(args.drafts)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Could not score drafts: {error}\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
