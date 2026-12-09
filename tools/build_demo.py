"""Build the offline HTML and a machine-readable regression report from the source."""

import argparse
from html import escape
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from incident_review.evaluation import evaluate
from incident_review.http_app import dataset


def build(directory: Path) -> None:
    evaluation = evaluate()
    if not evaluation["passed"]:
        raise ValueError("Regression suite failed. Run python -m incident_review eval first.")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "evaluation.json").write_text(json.dumps(evaluation, indent=2) + "\n", encoding="utf-8")
    payload = dataset()
    example = next(item for item in payload["cases"] if item["case"]["id"] == "checkout-rollout")
    case, decision = example["case"], example["analysis"]
    rows = "".join(
        f"<li><b>{escape(e['id'])} · {escape(e['at'][11:16])} UTC</b> &nbsp; {escape(e['summary'])}</li>"
        for e in case["evidence"] if e["id"] in decision["evidence_ids"]
    )
    fallback = (
        "<noscript><style>.shell{display:none}.static-case{max-width:48rem;margin:3rem auto;padding:1rem 2rem}"
        ".static-case li{margin:1rem 0}</style><main class='static-case'>"
        f"<h1>{escape(case['title'])}</h1><p>{escape(decision['summary'])}</p><ol>{rows}</ol>"
        f"<p>{escape(decision['next_step'])}</p><p>Enable JavaScript in a browser to explore all cases.</p>"
        "</main></noscript>"
    )
    data = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).replace("<", r"\u003c")
    template = (ROOT / "web/index.html").read_text(encoding="utf-8")
    replacements = {
        '<link rel="stylesheet" href="styles.css">': "<style>\n" + (ROOT / "web/styles.css").read_text(encoding="utf-8") + "\n</style>",
        '<script src="app.js"></script>': "<script>window.INCIDENT_DEMO=" + data + ";</script>\n<script>\n"
            + (ROOT / "web/app.js").read_text(encoding="utf-8") + "\n</script>",
    }
    start, end = template.index("<noscript>"), template.index("</noscript>") + len("</noscript>")
    template = template[:start] + fallback + template[end:]
    for original, expanded in replacements.items():
        if template.count(original) != 1:
            raise ValueError(f"Expected one asset marker: {original}")
        template = template.replace(original, expanded)
    (directory / "incident-evidence-demo.html").write_text(template, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "artifacts")
    build(parser.parse_args().out)
