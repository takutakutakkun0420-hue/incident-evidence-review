"""Deterministic review of curated incident snapshots. No network or runtime access."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path

CASES_DIR = Path(__file__).resolve().parent.parent / "cases"
LOOKBACK = timedelta(minutes=30)
MAX_CHAIN_SPAN = timedelta(minutes=15)
MAX_LAST_SAMPLE_AGE = timedelta(minutes=10)
HEALTHY_MAX_FAILURE_RATE = 0.01

# Each signal has a distinct collection origin. Two copies of the same log do
# not count as independent evidence. These labels are trusted fixture metadata.
SOURCES = {
    "revision_deployed": "deployment_audit",
    "revision_unready": "kube_events",
    "binding_removed": "iam_audit",
    "access_denied": "access_log",
    "pool_saturated": "pool_metrics",
    "acquire_timeout": "application_log",
    "request_errors": "service_metrics",
    "requests_healthy": "service_metrics",
    "probe_passed": "synthetic_probe",
}
# First signal, corroboration, and identifying fields shared by those two signals.
PATTERNS = {
    "rollout_regression": ("revision_deployed", "revision_unready", ("revision",)),
    "identity_denial": ("binding_removed", "access_denied", ("principal", "resource")),
    "pool_exhaustion": ("pool_saturated", "acquire_timeout", ("pool",)),
}
SUMMARIES = {
    "rollout_regression": "A rollout regression is a supported working hypothesis.",
    "identity_denial": "A workload access-policy change is a supported working hypothesis.",
    "pool_exhaustion": "Connection pool exhaustion is a supported working hypothesis.",
}
RATIONALES = {
    "rollout_regression": "A deployment audit precedes a readiness failure on the same revision. Service metrics then show failed requests.",
    "identity_denial": "An audited binding removal precedes a denial for the same principal and resource. Service metrics then show failed requests.",
    "pool_exhaustion": "Pool telemetry shows high occupancy and queued clients before the application reports checkout timeouts for the same pool. Service metrics then show failed requests.",
}
NEXT_STEPS = {
    "rollout_regression": "Compare readiness and request failures by revision before deciding whether to change rollout state.",
    "identity_denial": "Review the intended principal and resource with the service owner and inspect the effective access policy.",
    "pool_exhaustion": "Compare connection hold time and request concurrency with a known-good interval before changing pool limits.",
}


def _instant(raw: str) -> datetime:
    if not isinstance(raw, str):
        raise ValueError("Expected an ISO 8601 timestamp with a time zone")
    normalized = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    value = datetime.fromisoformat(normalized)
    if value.utcoffset() is None:
        raise ValueError("Timestamps must include a time zone")
    return value


def load_cases() -> list[dict]:
    """Load shipped snapshots in stable filename order."""
    snapshots = sorted(CASES_DIR.glob("*.json"))
    cases = [json.loads(path.read_text(encoding="utf-8")) for path in snapshots]
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Duplicate case ID")
    return cases


def _is_counter(value: object) -> bool:
    return type(value) is int and value >= 0


def _signal_is_usable(event: dict) -> bool:
    kind = event.get("kind")
    if kind not in SOURCES or event.get("source") != SOURCES[kind]:
        return False
    if kind in {"request_errors", "requests_healthy"}:
        count = event.get("requests")
        failures = event.get("failures")
        if not (_is_counter(count) and _is_counter(failures)):
            return False
        if count < 100 or failures > count:
            return False
        if kind == "request_errors":
            return failures / count >= 0.05
        return failures / count <= HEALTHY_MAX_FAILURE_RATE
    if kind == "pool_saturated":
        used, limit, waiters = (event.get(field) for field in ("in_use", "capacity", "waiters"))
        return (
            all(_is_counter(value) for value in (used, limit, waiters))
            and limit > 0 and 0.95 <= used / limit <= 1 and waiters > 0
        )
    if kind == "probe_passed":
        attempts = event.get("attempts")
        successes = event.get("successes")
        return (
            _is_counter(attempts) and _is_counter(successes)
            and attempts >= 3 and successes == attempts
        )
    return True


def _conflict_role(event: dict) -> str | None:
    """Classify a measurement that cannot support a decision by itself but can still contradict one.

    Support eligibility (volume, rate floor, probe attempts) is not a visibility rule. A request
    sample or probe from its trusted source with well-formed counters is a "failure" signal when it
    exceeds the healthy failure bound or a probe attempt failed, and a "recovery" signal otherwise.
    Unrecognized kinds, untrusted sources and malformed counters are not observations.
    """
    kind = event.get("kind")
    if kind not in SOURCES or event.get("source") != SOURCES[kind]:
        return None
    if kind in {"request_errors", "requests_healthy"}:
        count, failures = event.get("requests"), event.get("failures")
        if not (_is_counter(count) and _is_counter(failures)) or count == 0 or failures > count:
            return None
        return "failure" if failures / count > HEALTHY_MAX_FAILURE_RATE else "recovery"
    if kind == "probe_passed":
        attempts, successes = event.get("attempts"), event.get("successes")
        if not (_is_counter(attempts) and _is_counter(successes)) or attempts == 0 or successes > attempts:
            return None
        return "recovery" if successes == attempts else "failure"
    return None


def _context(case: dict, cutoff: datetime) -> tuple[list[tuple[datetime, dict]], list[tuple[datetime, dict, str]]]:
    """Return rows usable as support and, separately, in-scope timely rows that only count as conflicts."""
    visible = []
    conflicts = []
    ids = set()
    for event in case["evidence"]:
        event_id = event.get("id")
        if not isinstance(event_id, str) or not event_id or event_id in ids:
            raise ValueError("Every evidence row needs a unique non-empty ID")
        ids.add(event_id)
        if event.get("service") != case["service"]:
            continue
        if event.get("region", case["region"]) != case["region"]:
            continue
        observed = _instant(event["at"])
        if not timedelta(0) <= cutoff - observed <= LOOKBACK:
            continue
        if _signal_is_usable(event):
            visible.append((observed, event))
        elif role := _conflict_role(event):
            conflicts.append((observed, event, role))
    order = lambda item: (item[0], item[1]["id"])
    return sorted(visible, key=order), sorted(conflicts, key=order)


def _matching_chains(events: list, cutoff: datetime) -> dict:
    by_kind: dict[str, list] = {}
    for observed, event in events:
        by_kind.setdefault(event["kind"], []).append((observed, event))
    matches = {}
    for hypothesis, (first, second, fields) in PATTERNS.items():
        chains = product(
            by_kind.get(first, ()), by_kind.get(second, ()), by_kind.get("request_errors", ())
        )
        for (a, opener), (b, detail), (c, impact) in chains:
            same_subject = all(
                isinstance(opener.get(field), str)
                and opener[field].strip()
                and opener[field] == detail.get(field)
                for field in fields
            )
            timely = a < b < c and c - a <= MAX_CHAIN_SPAN and cutoff - c <= MAX_LAST_SAMPLE_AGE
            if same_subject and timely:
                # Entries are chronologically sorted, so repeated observations on
                # one subject resolve consistently even when input rows are shuffled.
                matches[hypothesis] = (opener, detail, impact)
    return matches


def _result(
    case: dict, disposition: str, hypothesis: str, summary: str,
    evidence: list | tuple, rationale: str, next_step: str
) -> dict:
    return {
        "case_id": case["id"],
        "disposition": disposition,
        "hypothesis": hypothesis,
        "summary": summary,
        "evidence_ids": [event["id"] for event in evidence],
        "next_step": next_step,
        "rationale": rationale,
    }


def analyze(case: dict) -> dict:
    """Return a bounded, read-only decision for the snapshot's service, region and as-of time."""
    cutoff = _instant(case["opened_at"])
    events, conflicts = _context(case, cutoff)
    matches = _matching_chains(events, cutoff)
    negative_signals = {
        "request_errors", "access_denied", "acquire_timeout", "revision_unready", "pool_saturated"
    }
    incidents = [e for _, e in events if e["kind"] in negative_signals]
    healthy = [(t, e) for t, e in events if e["kind"] == "requests_healthy"]
    probes = [(t, e) for t, e in events if e["kind"] == "probe_passed"]
    failing = [(t, e) for t, e, role in conflicts if role == "failure"]
    recovering = sorted(probes + [(t, e) for t, e, role in conflicts if role == "recovery"],
                        key=lambda item: (item[0], item[1]["id"]))
    if len(matches) > 1:
        cited_ids = {e["id"] for chain in matches.values() for e in chain}
        return _result(case, "insufficient", "undetermined", "Multiple explanations fit the available observations.",
                       [e for _, e in events if e["id"] in cited_ids],
                       "More than one independently corroborated sequence precedes the same service symptoms. The evidence cannot distinguish their contributions.",
                       "Break down failed requests by revision and dependency to separate the candidate explanations.")
    if matches:
        hypothesis, chain = next(iter(matches.items()))
        impact_time = _instant(chain[-1]["at"])
        later_healthy = [e for t, e in healthy if t >= impact_time]
        # A probe or a low-volume clean sample cannot establish health alone, yet it still
        # contradicts a current-impact statement when it is at or after the impact sample.
        later_recovery = [e for t, e in recovering if t >= impact_time]
        if later_healthy or later_recovery:
            return _result(case, "insufficient", "undetermined",
                           "Later request metrics conflict with the impact signal." if later_healthy
                           else "A later observation conflicts with the impact signal.",
                           [*chain, (later_healthy or later_recovery)[-1]],
                           "The historical sequence is supported, but the current symptom has a conflicting observation at or after the impact sample.",
                           "Check one more aligned observation window before describing the service's current state.")
        return _result(case, "supported", hypothesis, SUMMARIES[hypothesis], chain,
                       RATIONALES[hypothesis], NEXT_STEPS[hypothesis])
    if not incidents and not failing:
        for (a, metric), (b, probe) in product(reversed(healthy), reversed(probes)):
            if abs(a - b) <= MAX_CHAIN_SPAN and cutoff - min(a, b) <= MAX_LAST_SAMPLE_AGE:
                pair = sorted((metric, probe), key=lambda item: (_instant(item["at"]), item["id"]))
                return _result(case, "no_impact", "healthy", "Two independent observations show no impact in the sampled window.",
                               pair, "In-scope request metrics and a separate synthetic probe both show successful traffic. This conclusion applies only to the observed scope and interval.",
                               "Continue normal monitoring and recheck if fresh customer-impact signals appear.")
    clues = [e for _, e in sorted(events + failing, key=lambda item: (item[0], item[1]["id"]))]
    if not clues:
        rationale = "The snapshot contains no in-scope, timely measurement from a recognized source."
    elif healthy or probes:
        rationale = "A healthy conclusion requires recent service metrics and independent successful probes with no conflicting failure signal."
    elif not incidents and not failing:
        rationale = "Change records alone do not show a customer-visible failure."
    else:
        rationale = "No complete sequence connects two independent, correctly ordered signals on the same subject to a recent service-level failure."
    return _result(case, "insufficient", "undetermined", "The available evidence does not support a single working hypothesis.",
                   clues, rationale, "Collect a time-aligned service measurement and an independent observation for the affected resource.")
