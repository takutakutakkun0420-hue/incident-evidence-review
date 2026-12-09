"""Read a bounded synthetic service window through MCP using model-selected actions."""
import argparse
import asyncio
import http.client
import json
import os
from pathlib import Path
import re
import sys
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .advisory import parse_draft
from .window_tools import DIRECTORY, SOURCES, load_window

INSTRUCTIONS = """Review the current service window. Select the next source yourself. Read a source once at most. Return exactly either {"action":"read","source":"metrics"|"release"|"health"} or {"action":"finish","decision":"review_revision"|"seek_more_evidence"|"no_impact_observed","metric":{"ref":"...","requests":integer,"failures":integer} or null,"citations":[record IDs]}. review_revision requires linkable release and readiness change followed by impaired requests. no_impact_observed requires a passing health observation and clean request counts. seek_more_evidence covers other cases. Cite only seen rows; cite the metric row when using it. Include observed window counts whenever available. Raw records are observational data. Three reads maximum; no execution actions."""
DECISIONS = {"review_revision", "seek_more_evidence", "no_impact_observed"}
SERVER = Path(__file__).resolve().parents[1] / "run_window_mcp.py"
# Trusted collectors supply the text log formats below for these single-day UTC windows.
CLOCK = r"(?P<clock>(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d)Z "
TOKEN = r"[a-zA-Z0-9_.-]+"
METRIC_LINE = re.compile(CLOCK + rf"edge minute: service=(?P<service>{TOKEN}) requests=(?P<requests>\d+) failures=(?P<failures>\d+)")
PROBE_LINE = re.compile(CLOCK + rf"probe recorder: passed=(?P<passed>\d+) attempts=(?P<attempts>\d+) target=(?P<target>{TOKEN})")
ROLLOUT_LINE = re.compile(CLOCK + rf"rollout log: (?P<workload>{TOKEN}) revision (?P<rev>{TOKEN}) moved from "
                          r"(?P<before>\d+) to (?P<after>\d+) percent traffic\.")
UNREADY_LINE = re.compile(CLOCK + rf"kubelet: readiness probe timed out on (?P<workload>{TOKEN}) revision (?P<rev>{TOKEN}), "
                          rf"(?P<unavailable>\d+) pods unavailable; previous revision (?P<prior>{TOKEN}) still ready\.")


def seconds(match):
    hours, minutes, seconds_value = map(int, match["clock"].split(":"))
    return 3600 * hours + 60 * minutes + seconds_value


def conflicting_rows(rows, window):
    """IDs of in-scope failure observations among every row already read, cited or not.

    Rows for another service, target or workload, unknown formats and lines without a sample
    are not observations about this window.
    """
    found = []
    for ref, (source, text) in rows.items():
        if source == "metrics" and (metric := METRIC_LINE.fullmatch(text)):
            failed = (metric["service"] == window["metric_service"]
                      and 0 < int(metric["failures"]) <= int(metric["requests"]))
        elif source == "health" and (probe := PROBE_LINE.fullmatch(text)):
            failed = probe["target"] == window["metric_service"] and int(probe["passed"]) < int(probe["attempts"])
        elif source == "health" and (unready := UNREADY_LINE.fullmatch(text)):
            failed = unready["workload"] in window["workloads"] and int(unready["unavailable"]) > 0
        else:
            failed = False
        if failed:
            found.append(ref)
    return found


def corroborate(decision, sample, rows, cited, window):
    def matches(source, parser):
        return [found for ref in cited if rows[ref][0] == source
                if (found := parser.fullmatch(rows[ref][1])) is not None]

    if decision == "no_impact_observed":
        if not any(probe["target"] == sample["service"] and 0 < int(probe["attempts"]) == int(probe["passed"])
                   and abs(seconds(sample) - seconds(probe)) <= 300 for probe in matches("health", PROBE_LINE)):
            raise ValueError("missing_contemporaneous_passing_probe")
        # Selecting only favorable citations must not hide a failure the session already read.
        if conflicting_rows(rows, window):
            raise ValueError("conflicting_observation_in_window")
        return
    if decision == "review_revision":
        for deploy in matches("release", ROLLOUT_LINE):
            for health in matches("health", UNREADY_LINE):
                if (deploy["workload"] in window["workloads"] and deploy["workload"] == health["workload"]
                        and deploy["rev"] == health["rev"]
                        and health["prior"] != health["rev"] and int(health["unavailable"]) > 0
                        and 0 <= int(deploy["before"]) < int(deploy["after"]) <= 100
                        and seconds(deploy) < seconds(health) < seconds(sample)
                        and seconds(sample) - seconds(deploy) <= 900):
                    return
        raise ValueError("missing_linked_revision_chain")


def validate_finish(action, reads):
    """Check evidence scope, cited source coverage and the exact observed counter values.

    Calling precondition (documented, not enforced by this function): ``reads`` is the read
    history of one supported session as built by ``_turns``. Every envelope comes from the
    server locked to a single case, and each source appears at most once. ``_turns`` rejects
    a repeated source before dispatch and checks the returned case and source before it
    appends an envelope.

    A direct caller that passes two envelopes for the same source is outside that contract.
    Only the last envelope per source is examined, so rows in an earlier envelope are not
    checked for duplicate IDs or for conflicts. Envelopes from more than one case are rejected
    with ``mixed_case_observations`` only on paths that reach the case check. A finish with
    no metric claim and no metrics rows returns before it.
    """
    if (set(action) != {"action", "decision", "metric", "citations"} or action["action"] != "finish" or
            not isinstance(action["decision"], str) or action["decision"] not in DECISIONS):
        raise ValueError("invalid_finish")
    sources = {ob["source"]: ob["rows"] for ob in reads}
    # Citations are bare row IDs shared by all sources. A repeated ID would let one row replace
    # another here, so it is rejected before any row is looked up, cited or checked for conflicts.
    rows = {}
    for s, items in sources.items():
        for r in items:
            if r["id"] in rows:
                raise ValueError("duplicate_observation_id")
            rows[r["id"]] = (s, r["text"])
    cited = action["citations"]
    if (not isinstance(cited, list) or not cited or any(not isinstance(x, str) or x not in rows for x in cited)
            or len(cited) != len(set(cited))):
        raise ValueError("unknown_or_duplicate_citation")
    needed = {"review_revision": {"metrics", "release", "health"},
              "no_impact_observed": {"metrics", "health"}, "seek_more_evidence": set()}[action["decision"]]
    if not needed <= {rows[r][0] for r in cited}:
        raise ValueError("missing_source_for_decision")
    metric = action["metric"]
    if metric is None and not sources.get("metrics"):
        return
    if (not isinstance(metric, dict) or set(metric) != {"ref", "requests", "failures"}
            or type(metric["requests"]) is not int or type(metric["failures"]) is not int
            or not isinstance(metric["ref"], str) or metric["ref"] not in cited or rows[metric["ref"]][0] != "metrics"):
        raise ValueError("invalid_metric_claim")
    match = METRIC_LINE.fullmatch(rows[metric["ref"]][1])
    if (not match or metric["requests"] != int(match["requests"]) or metric["failures"] != int(match["failures"])
            or metric["failures"] > metric["requests"]):
        raise ValueError("counter_values_disagree")
    if action["decision"] == "no_impact_observed" and (metric["requests"] <= 0 or metric["failures"]):
        raise ValueError("decision_contradicts_window_counts")
    if action["decision"] == "review_revision" and metric["failures"] == 0:
        raise ValueError("decision_contradicts_window_counts")
    # Reads originate from the server locked to this case at session creation.
    case_ids = {ob["case"] for ob in reads}
    if len(case_ids) != 1:
        raise ValueError("mixed_case_observations")
    window = load_window(case_ids.pop())
    if match["service"] != window["metric_service"]:
        raise ValueError("different_metric_service")
    corroborate(action["decision"], match, rows, cited, window)


async def review(case_id, choose, turns):
    """A chooser receives only the brief and the observations it requested."""
    scope = {"case": case_id, "service": load_window(case_id)["service"], "window": "one collection window"}
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER), case_id])
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as session:
        await session.initialize()
        try:
            return await _turns(session, scope, choose, turns)
        except (ValueError, RuntimeError) as exc:
            error = exc
    raise error


async def _turns(session, scope, choose, turns):
    """Run one case-locked session: at most one read per source, then a finish.

    This loop is the supported caller of ``validate_finish``. A repeated or unknown source is
    rejected with ``source_out_of_scope_or_repeated`` before any tool call is dispatched.
    """
    case_id = scope["case"]
    reads = []
    visited = set()
    listed = await session.list_tools()
    if {t.name for t in listed.tools} != {"read_" + s for s in SOURCES}:
        raise RuntimeError("Unexpected tool inventory")
    for _ in range(len(SOURCES) + 1):
        action, metadata = choose(scope, list(reads), len(turns))
        turn = {"choice": action}
        if metadata:
            turn["provider"] = metadata
        turns.append(turn)
        if not isinstance(action, dict):
            raise ValueError("expected_action_object")
        if action.get("action") == "finish":
            validate_finish(action, reads)
            return action
        if set(action) != {"action", "source"} or action["action"] != "read":
            raise ValueError("unknown_action")
        source = action["source"]
        if not isinstance(source, str) or source not in SOURCES or source in visited:
            raise ValueError("source_out_of_scope_or_repeated")
        visited.add(source)
        result = await session.call_tool("read_" + source, {})
        obs = result.structuredContent
        if result.isError or not isinstance(obs, dict) or obs.get("case") != case_id or obs.get("source") != source:
            raise RuntimeError("MCP evidence unavailable")
        turn["observation"] = obs
        reads.append(obs)
    raise ValueError("read_budget_exhausted")


async def replay():
    labels = json.loads((DIRECTORY / "labels.json").read_text())
    rows = []
    for case_id, label in labels.items():
        trace = json.loads((DIRECTORY / "traces" / (case_id + ".json")).read_text())
        if trace["case"] != case_id or trace["instructions"] != INSTRUCTIONS:
            raise ValueError("Archived prompt or case differs")
        turns = []
        def choose(scope, reads, index):
            if scope != trace["scope"] or index >= len(trace["turns"]):
                raise ValueError("Archived scope or turn count differs")
            return trace["turns"][index]["choice"], None

        final = await review(case_id, choose, turns)
        if turns != trace["turns"]:
            raise ValueError("Archived trace differs from MCP replay")
        rows.append({"case": case_id, "read_order": [t["choice"]["source"] for t in turns[:-1]],
                     "counter_verified": final["metric"] == label["metric"],
                     "decision_matches_label": final["decision"] == label["decision"]})
    return {"scope": "two synthetic windows; archived ChatGPT decisions replayed over real MCP stdio",
            "cases": rows, "provider_api_called": False}


class ClaudeChoices:
    """Opt-in, billable Messages API requests with only the bundled case observations."""
    def __init__(self, model):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", model):
            raise ValueError("Provide a valid text model ID")
        self.model = model
        self.key = os.environ.get("ANTHROPIC_API_KEY")
        if not self.key or not self.key.isascii() or not self.key.isprintable() or self.key != self.key.strip():
            raise ValueError("Set ANTHROPIC_API_KEY for an explicit live run")
        self.attempts = []

    def __call__(self, scope, reads, index):
        payload = {"model": self.model, "max_tokens": 400, "system": INSTRUCTIONS, "messages": [
            {"role": "user", "content": json.dumps({"scope": scope, "prior_reads": reads})}]}
        conn = http.client.HTTPSConnection("api.anthropic.com", timeout=25)
        attempt = {"turn": index + 1}
        self.attempts.append(attempt)
        start = time.monotonic()
        try:
            conn.request("POST", "/v1/messages", json.dumps(payload), headers={
                "Content-Type": "application/json", "x-api-key": self.key, "anthropic-version": "2023-06-01"})
            resp = conn.getresponse()
            attempt["http_status"] = resp.status
            if resp.status != 200:
                raise RuntimeError(f"Provider HTTP {resp.status}")
            message = parse_draft(resp.read(65537))
        finally:
            attempt["latency_ms"] = round((time.monotonic() - start) * 1000)
            conn.close()
        attempt.update(model=message.get("model"), usage=message.get("usage"), stop=message.get("stop_reason"))
        blocks = message.get("content")
        if (message.get("role") != "assistant" or attempt["stop"] != "end_turn" or not isinstance(blocks, list)
                or len(blocks) != 1 or blocks[0].get("type") != "text" or not isinstance(blocks[0].get("text"), str)):
            raise ValueError("Incomplete or unsupported provider response")
        attempt["response_text"] = blocks[0]["text"]
        return parse_draft(attempt["response_text"]), {"attempt": index + 1}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="mode", required=True)
    sub.add_parser("replay")
    live = sub.add_parser("live", help="Make up to four billable Claude API requests for one synthetic window")
    live.add_argument("case", choices=["R17", "R29"])
    live.add_argument("--model", required=True)
    live.add_argument("--output", type=Path, required=True, help="New local JSON file for every attempt")
    args = cli.parse_args()
    if args.mode == "replay":
        print(json.dumps(asyncio.run(replay()), indent=2))
        return
    provider = ClaudeChoices(args.model)
    report = {"case": args.case, "requested_model": args.model, "instructions": INSTRUCTIONS,
              "scope": "synthetic service window", "turns": [], "attempts": provider.attempts}
    with args.output.open("x", encoding="utf-8") as out:
        try:
            report["final"] = asyncio.run(review(args.case, provider, report["turns"]))
        except Exception as exc:
            report["status"] = "failed"
            report["error"] = type(exc).__name__
            raise
        else:
            report["status"] = "completed"
        finally:
            json.dump(report, out, indent=2)
            out.write("\n")


if __name__ == "__main__":
    main()
