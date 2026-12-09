"""Command-line entry point for the bundled portfolio demo."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .core import analyze, load_cases
from .evaluation import evaluate
from .http_app import serve


def print_json(value: object) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False))


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m incident_review")
    subs = parser.add_subparsers(dest="command", required=True)
    web = subs.add_parser("serve", help="Open the local synthetic review desk")
    web.add_argument("--port", type=int, default=8765)
    subs.add_parser("cases", help="List the bundled cases")
    subs.add_parser("mcp", help="Run the optional MCP stdio server")
    ev = subs.add_parser("eval", help="Run regression and perturbation checks")
    ev.add_argument("--json", action="store_true")
    for name in ("review", "packet", "validate", "advise"):
        cmd = subs.add_parser(name)
        cmd.add_argument("case_id")
        if name == "validate":
            cmd.add_argument("draft", type=Path)
        if name == "advise":
            cmd.add_argument("--model", required=True)
    args = parser.parse_args()
    if args.command == "serve":
        try:
            serve(args.port)
        except KeyboardInterrupt:
            pass
        return 0
    if args.command == "mcp":
        try:
            from .mcp_server import create_server
        except ModuleNotFoundError as error:
            if error.name != "mcp":
                raise
            parser.exit(2, "Optional MCP dependency missing. Install requirements-mcp.txt.\n")
        create_server().run(transport="stdio")
        return 0
    if args.command == "eval":
        result = evaluate()
        if args.json:
            print_json(result)
        else:
            print(f"Cases: {result['cases_passed']}/{result['case_count']} | "
                  f"Evidence sets: {result['reference_sets_matched']}/{result['reference_sets_checked']} | "
                  f"Perturbations: {result['perturbations_passed']}/{result['perturbations']} | "
                  f"False support: {result['false_supported']}/{result['non_supported_cases']}")
            for item in result["cases"] + result["checks"]:
                if not item["passed"]:
                    print_json(item)
        return 0 if result["passed"] else 1
    cases = load_cases()
    if args.command == "cases":
        for case in cases:
            print(f"{case['id']:24} {case['title']}")
        return 0
    case = next((c for c in cases if c["id"] == args.case_id), None)
    if case is None:
        parser.exit(2, "Unknown case. Use the cases command to list available IDs.\n")
    result = analyze(case)
    if args.command == "review":
        print_json(result)
        return 0
    from .advisory import call_anthropic, request_packet, validate_draft
    if args.command == "packet":
        print_json(request_packet(case, result))
    elif args.command == "validate":
        if args.draft.stat().st_size > 64_000:
            raise ValueError("Draft exceeds 64 KB")
        from .advisory import parse_draft
        draft = parse_draft(args.draft.read_text(encoding="utf-8"))
        print_json(validate_draft(case, result, draft))
    elif args.command == "advise":
        print_json(call_anthropic(case, result, args.model))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, OSError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(2)
