"""Score a fixed regression suite and deterministic perturbations. No model calls."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from .core import analyze, load_cases

ROOT = Path(__file__).resolve().parent.parent


def evaluate() -> dict:
    labels = json.loads((ROOT / "evals" / "reference.json").read_text(encoding="utf-8"))
    cases = load_cases()
    if not cases or {case["id"] for case in cases} != set(labels):
        raise ValueError("Fixture IDs and reference IDs must match exactly")

    results = []
    checks = []
    for case in cases:
        case_id = case["id"]
        disposition, hypothesis, required_ids = labels[case_id]
        result = analyze(case)
        cited = result["evidence_ids"]
        exists = set(cited) <= {row["id"] for row in case["evidence"]} and len(cited) == len(set(cited))
        exact_decision = (result["disposition"], result["hypothesis"]) == (disposition, hypothesis)
        exact_support = set(cited) == set(required_ids) if required_ids else None
        results.append({
            "case_id": case_id, "expected": disposition, "actual": result["disposition"],
            "hypothesis": result["hypothesis"], "expected_hypothesis": hypothesis,
            "decision_correct": exact_decision, "citations_resolve": exists,
            "reference_support_matches": exact_support,
            "passed": exact_decision and exists and exact_support is not False,
        })

        permuted = {**case, "evidence": list(reversed(case["evidence"]))}
        checks.append({"case_id": case_id, "check": "reverse_input_order", "passed": analyze(permuted) == result})
        # Copy the whole timeline under an unrelated service. Citing this feed
        # would be a mistake even when its timing and revision look identical.
        foreign = [{**row, "id": "other-" + row["id"], "service": "unrelated-example-svc"}
                   for row in case["evidence"]]
        with_foreign = {**case, "evidence": foreign + case["evidence"]}
        checks.append({"case_id": case_id, "check": "foreign_service_noise", "passed": analyze(with_foreign) == result})
        if required_ids:
            for identifier in required_ids:
                reduced = deepcopy(case)
                reduced["evidence"] = [r for r in reduced["evidence"] if r["id"] != identifier]
                checks.append({"case_id": case_id, "check": "remove_" + identifier,
                               "passed": analyze(reduced)["disposition"] == "insufficient"})

    positives = [r for r in results if r["expected"] == "supported"]
    negatives = [r for r in results if r["expected"] != "supported"]
    compared = [r for r in results if r["reference_support_matches"] is not None]
    return {
        "scope": "Authored synthetic regression fixtures, no live traffic or model calls.",
        "case_count": len(results), "cases_passed": sum(r["passed"] for r in results),
        "supported_cases": len(positives), "non_supported_cases": len(negatives),
        "false_supported": sum(r["actual"] == "supported" for r in negatives),
        "supported_correct": sum(r["decision_correct"] for r in positives),
        "abstention_cases": sum(r["expected"] == "insufficient" for r in results),
        "reference_sets_checked": len(compared),
        "reference_sets_matched": sum(r["reference_support_matches"] for r in compared),
        "perturbations": len(checks), "perturbations_passed": sum(c["passed"] for c in checks),
        "passed": all(r["passed"] for r in results) and all(c["passed"] for c in checks),
        "cases": results, "checks": checks,
    }
