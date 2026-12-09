# Incident Evidence Review

A read-only incident triage workbench for an on-call engineer preparing a handoff. A reviewer can follow each evidence citation, inspect the underlying fields, record a decision and export a Markdown handoff. All services, timelines and observations are synthetic.

This is an independent portfolio project built with AI coding assistants. It has not been deployed to production, has not read real telemetry and makes no claim about a customer incident. Read [boundaries and limits](docs/BOUNDARIES-AND-LIMITS.md) for exact edge behavior and for what the evidence does not establish.

**Start with [the standalone HTML demo](artifacts/incident-evidence-demo.html).** Download it and open it in a desktop browser. GitHub's source viewer displays HTML as text. The downloadable HTML includes its cases, JavaScript and styles. It is generated from this repository by `python3 tools/build_demo.py`.

## Try two decisions

1. **Checkout failures after a canary release** (`checkout-rollout`). A release audit records revision r185. The readiness failure names r185. Edge telemetry later records 153 failed requests out of 1,800. Click E2, E3 and E4 to inspect the originals. In the evidence-gap panel, remove E1 to retain the finding, then remove E3 to see the policy withhold the hypothesis. Each alternative is recomputed by the Python policy from the remaining records. The indicated next check compares revisions before considering a rollout change.
2. **Two explanations fit settlement failures** (`mixed-signals`; search the ID). A rollout issue and a connection pool bottleneck each fit the observation window. The policy withholds a single cause. Open **Compare two AI drafts** to inspect the two actual recorded responses and their validator outcomes. Select **Request more evidence**, enter what to split by revision or dependency, and export the handoff.

The browser keeps reviewer notes per case on that device when local storage is available, with an in-tab fallback. Exports include the case timeline, system assessment, and the reviewer's own decision. An approval label records an opinion about the assessment. There is no deployment or incident action behind it.

## Run from source

Use Python 3.11 or later from the project root. It has been run on CPython 3.12.12 on macOS arm64 locally, and on CPython 3.11.18 and 3.12.16 on a hosted Linux x86_64 runner. Other combinations have not been run. See [verified environment](#verified-environment). The core, HTTP server, evaluator, and optional HTTPS adapter use the standard library. The MCP server has a separate dependency.

```sh
python3 -m incident_review eval
python3 -m incident_review serve
```

Open http://127.0.0.1:8765 in your browser. For a terminal-only tour:

```sh
python3 -m incident_review cases
python3 -m incident_review review checkout-rollout
python3 -m incident_review review mixed-signals
python3 -m incident_review packet checkout-rollout
python3 -m incident_review validate checkout-rollout artifacts/example-draft.json
python3 -m unittest discover -s tests -v
python3 tools/build_demo.py
```

The example draft is a hand-authored format illustration. Tests skip MCP if its SDK is unavailable. Install the optional dependency below to exercise the actual stdio transport.

### Full test suite

The suite has 89 test methods. Running all of them needs both pinned requirements and permission to bind a loopback port.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -c constraints-pinned.txt -r requirements-mcp.txt -r requirements-review.txt
.venv/bin/python -m pip check
.venv/bin/python -m unittest discover -s tests -v
```

Without the MCP SDK, the MCP tests are reported as skipped. The review-gate tests import `cryptography` and need it installed. The two requirement files pin `mcp` and `cryptography` only. [constraints-pinned.txt](constraints-pinned.txt) pins those two and their 27 transitive dependencies to the versions that were installed and tested. It pins versions only. It is not a hash-verified lock file: it has no `--hash` entries, and pip does not check file digests when it is used. Without `-c constraints-pinned.txt`, pip chooses whatever transitive versions are current on the day of the install, and those may differ from the tested ones.

### Verified environment

On 2026-12-09 the two requirement files were installed from PyPI into an empty virtual environment with no package cache, twice: once without constraints and once with `-c constraints-pinned.txt`. Both installs produced the same 29 packages. In each environment `pip check` reported no broken requirements, all 89 test methods passed with none skipped, and the six archived result files listed under [Regenerating the archived results](#regenerating-the-archived-results) were reproduced byte-for-byte. Both runs were on one machine: CPython 3.12.12, macOS 26.5.1 on arm64, pip 25.0.1, SQLite 3.50.4.

Also on 2026-12-09, the hosted workflow in `.github/workflows/verify.yml` ran on the initial commit `e6579b68074fefd57a8d9d5ad6e969890581e796` and both of its jobs passed: [GitHub Actions run 48244110319](https://github.com/takutakutakkun0420-hue/incident-evidence-review/actions/runs/48244110319). One job used CPython 3.11.18 and the other CPython 3.12.16, each on a GitHub-hosted Ubuntu 26.04.1 LTS x86_64 runner (image `ubuntu-26.04`, version 20261129.15.1) with pip 26.3 and SQLite 3.46.1. In each job the constrained install matched all 29 pinned versions, `pip check` reported no broken requirements, the same 89 test methods passed with none skipped, the deterministic synthetic evaluation printed the figures shown under [Evaluation](#evaluation), and `git diff` found no difference between the six regenerated archived result files and the committed ones. That run covers that commit only. A later commit is covered only by its own run.

| Python | Platform | Status |
| --- | --- | --- |
| 3.12.12 | macOS arm64 | Installed and run locally, as described above |
| 3.12.16 | Ubuntu 26.04.1 LTS x86_64, GitHub-hosted runner | Passed in the hosted run above, on the initial commit |
| 3.11.18 | Ubuntu 26.04.1 LTS x86_64, GitHub-hosted runner | Passed in the hosted run above, on the initial commit |
| 3.10 | Any | Not usable with the pinned file: seven pinned versions require Python 3.11 or later. Not run without it. |
| Any | Windows, Linux arm64, macOS x86_64 | Not run and not resolved |

Python 3.11 is the intended minimum. The only 3.11 release that has been run is 3.11.18, on the hosted Linux runner. The workflow file lists 3.11 and 3.12 on Linux. Other Python releases, Linux distributions and runner images have not been run. These results describe the listed interpreter, platform and commit combinations only. The test suite and evaluation are deterministic and use synthetic data, and the archived results are replays of stored inputs, so a passing run says nothing about other platforms, production use or live model behavior.

### Regenerating the archived results

Six files under `artifacts/` are produced by code in this repository from the bundled fixtures and archived model outputs. Regenerating them replays stored inputs. It makes no model or provider request and is not a live model evaluation.

| Archived file | Command |
| --- | --- |
| `artifacts/tool-loop-replay.json` | `python -m incident_review.tool_loop replay` |
| `artifacts/draft-sample-results.json` | `python tools/replay_draft_sample.py` |
| `artifacts/independent-cases.json` | `python tools/independent_replay.py` |
| `artifacts/review-receipt.json` (unsigned outcome summary) | `python -m review_gate` |
| `artifacts/evaluation.json` and `artifacts/incident-evidence-demo.html` | `python tools/build_demo.py` |

The first four commands print to standard output. `build_demo.py` writes both files and accepts `--out <directory>`.

## Architecture and responsibility

| Component | Input | Output |
| --- | --- | --- |
| Evidence policy | Typed records in a scoped, as-of snapshot | A supported hypothesis, insufficient evidence, or no observed impact, with case-local IDs |
| Browser and CLI | The snapshot and policy result | Reviewable timeline and next verification. The browser adds local review and handoff export |
| Read-only MCP server | A bundled case ID | Case list, complete case review, or minimized advisory packet |
| Optional model adapter | A minimized packet of selected facts | A draft note with citations. A local validator checks the case, disposition and citation set |
| Evaluator | Frozen reference labels, required evidence, input perturbations | Per-case results, exact evidence agreement, false-supported counts and perturbation outcomes |

Exact limits, including the rule that a clean observation at the same instant as the impact sample counts as a conflict, are tabulated in [boundaries and limits](docs/BOUNDARIES-AND-LIMITS.md). A supported result describes a historical sequence in the snapshot. It does not state current severity or recovery.

Source names and timestamps are trusted fixture metadata. An eligible working hypothesis requires three correctly ordered observations in the same scope, involving matching revision, identity/resource or pool identifiers. Service impact is at least 5% failed requests across at least 100 requests. Observations must be within the past 30 minutes, the sequence within 15 minutes, and the final impact no older than 10 minutes. A healthy result requires both a successful probe and a recent request sample. Those thresholds decide what can support a decision, not what is visible. Within the same service, region and 30-minute window, a request sample above 1% failures or a probe with a failed attempt withholds a healthy result even when it is below the volume or 5% impact floor. A clean request sample or a passing probe at or after the impact sample withholds a supported hypothesis even when it could not establish health alone. Unrecognized kinds, untrusted source labels and malformed counters are not treated as observations. Thresholds are choices for these fixtures. A model cannot change the policy result or invoke a cloud operation through these tools. Draft prose still needs a reviewer to check factual meaning.

## Evaluation

| Check | Measured result |
| --- | --- |
| Authored synthetic cases whose decision (disposition and hypothesis) matched the reference label | 14/14 |
| Cases supporting a single adverse hypothesis | 6/6 matched their reference decisions |
| False supported findings on six ambiguous and two healthy cases | 0/8 |
| Exact reference evidence set, on the 8 of those 14 cases that have one (six supported, two healthy) | 8/8 |
| Reverse the timeline array or duplicate observations for an unrelated service | 28/28 unchanged |
| Remove one required citation from a supported or healthy case | 22/22 moved to insufficient evidence |

The cases and rules were developed together. Read [the reference labels](evals/reference.json) and [the full run](artifacts/evaluation.json). These checks exercise policy behavior on a small regression suite. The 8 evidence sets belong to 8 of the same 14 cases, so the two figures are not added. The 50 input variations are 14 order reversals, 14 unrelated-service copies and 22 single-record removals. They cover input order, unrelated-service noise and removal of a required record. They do not exercise the time windows, numerical thresholds or region scope: in single-rule mutation experiments on an earlier revision the 14 cases and 50 variations still passed when each of those rules was altered. Those rules are checked separately, by later authored before/on/after tests in `tests/test_policy_boundaries.py`, and conflicting-row visibility by `tests/test_conflicting_evidence.py`. These are rule checks written alongside the policy, not an independent or held-out model evaluation. Operational false-positive rates, MTTR, production adoption and live Anthropic API performance have not been measured. For a customer pilot, hold out incidents from a separate period, independently label them with two reviewers, and measure unsupported confident findings, useful coverage and minutes of review per case against the existing process.

### Historical targeted mutation result

This result is historical. It was not produced on the code in this repository, and no mutation run has been made on the current code.

In a separate review session run with an AI coding assistant, 49 targeted single-rule mutations were applied to the snapshot policy and the window verifier at an earlier revision of the private source repository this project was extracted from. That revision is commit `8764899f24dc39c925f23ab15d2feea19487081e`. It is not part of this repository's history and is not publicly available. The test suite at that revision had 74 methods and detected 48 of the 49 mutations, so the raw result is 48/49. The one survivor, labelled T16, removes a 15-minute pair clause that a 10-minute age clause already implies for timestamps at or before the as-of time. The reviewing AI session judged T16 equivalent to the unmodified code, which gives 48/48 for the mutations it judged non-equivalent. That equivalence judgment was made by the AI review session. It is not an independent human determination. The mutations were hand-selected, not exhaustive, and did not touch the review gate, the advisory validator, the HTTP layer or the browser code. The suite now has 89 methods.

## What the assistant got wrong

In a five-case drafting exercise, two first responses cited real symptoms but selected “supported” when the evidence did not identify a single cause. The validator rejected both. After clarifying that decision in the prompt, a fresh assistant session produced five accepted drafts on the same five inputs. The original and revised prompts, all ten raw outputs and the case map are preserved. The sample was reused for development. Results describe those two batches only. Two batches of five on the same inputs do not show that the prompt change caused the difference, and they are not an estimate of model improvement.

Run `python3 tools/replay_draft_sample.py` to score the archived responses. Read the [experiment and failure analysis](evals/draft-sample/README.md). The optional Claude API was not called.

## Use with Claude Code or Codex

From the repository root on macOS/Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-mcp.txt
.venv/bin/python -m unittest discover -s tests -p 'test_integration.py' -v
```

Register the local server with the client you use. Absolute paths let the client start it from a different working directory.

```sh
claude mcp add --transport stdio --scope local incident-review -- "$PWD/.venv/bin/python" "$PWD/run_mcp.py"
```

```sh
codex mcp add incident-review -- "$PWD/.venv/bin/python" "$PWD/run_mcp.py"
```

Ask the client: “Use inspect_case on mixed-signals. Identify the two candidate explanations, cite the records, and give one observation that would separate them.” To produce a structured note, request an advisory_packet and follow its response schema. The MCP service itself makes no model or cloud call. An AI client may transmit the returned synthetic evidence to its configured model provider.

Read [model use and evaluation](docs/MODEL.md) for offline draft import, local replay scoring and the optional Anthropic API. Actual SDK protocol negotiation, tool discovery, all three tool calls and an unknown ID were tested. End-to-end behavior in the branded clients and live Anthropic output remain unmeasured.

## Portfolio materials

- [Standalone HTML demo](artifacts/incident-evidence-demo.html), regenerated by `python3 tools/build_demo.py`
- [Japanese quick start and technical discussion guide](docs/START-JA.md)

The demo uses the same synthetic records as the tests. No claim of a customer deployment, billing history or business impact accompanies this example.

### Review handoff

[Follow-up approval design](docs/REVIEW-GATE.md) · [Recorded outcomes of the five-path receipt demo](artifacts/review-receipt.json). That file is a verification-outcome summary from `python -m review_gate`. It holds no signed envelope, signature or key, because the demo signs with a disposable key and discards it. Install `requirements-review.txt` to run the full test suite and `python -m review_gate`.

The signed object is the envelope the demo builds in memory. The stored JSON is an unsigned summary of what the verifier decided. A valid signature shows possession of a local key. It does not identify a person. The reviewer label in the browser is a local note with no verified identity.

### Second-author cases

A separate assistant authored six fresh cases and labels from a signal dictionary while the policy stayed frozen. All six disposition decisions agreed, including a conflicting pair of hypotheses, an unrelated access change and healthy observations following a deployment. The three supported hypotheses also agreed. Raw JSON label pairs matched on 3/6. The independent author used null for absence of a cause, while the policy emitted `undetermined` or `healthy`; the report retains both raw representations and applies an explicit mapping for semantic comparison. This checks transfer to independently authored synthetic examples. That comparison ran against the policy file recorded in [the archived result](artifacts/independent-cases-policy-44e700ce.json). The policy was later corrected so that sub-threshold conflicting rows stay visible. The current artifact is a regression replay of the same six inputs under the corrected policy with unchanged decisions. It is not a second independent trial.

[Inputs and labels](evals/independent-cases/) · [All six raw comparisons](artifacts/independent-cases.json) · Reproduce with `python tools/independent_replay.py`.

## Model-selected reads on two service windows

The [window review](docs/WINDOW-REVIEW.md) adds a separate bounded agent loop over raw synthetic operational records. On one window the model chose metrics, release and health. On the other it stopped after metrics and health. The model's first choices were relayed from a ChatGPT conversation through real MCP stdio. Replay the five reads and compare both final decisions with the fixed labels using `python -m incident_review.tool_loop replay`. The numerical-claim verifier compares the reported failure count to the cited counter line. Live provider performance and semantic accuracy on independent incidents are open measurements.

The window reviewer supports one case per session and one read per source. The session loop enforces both before a tool call is dispatched. The finish check relies on that loop and is not a general API for externally supplied read histories. See the [session contract](docs/BOUNDARIES-AND-LIMITS.md#session-contract-for-the-window-reviewer).

Local validation is claimed for two supported paths only. On the drafting path, a draft passed to `python -m incident_review validate` or returned to the `advise` command is checked for case identity, disposition and citation set. On the window-review path, a finish produced inside the session loop is checked against the rows that session received, subject to the case, source, time and session contracts documented in [boundaries and limits](docs/BOUNDARIES-AND-LIMITS.md). Direct calls to helper functions such as `validate_finish` outside the session loop are not covered by the session guarantees, and two such out-of-contract behaviors are documented there.

## Development, review and attribution

I directed the development of this AI-assisted portfolio project, defining its objectives, scope, acceptance criteria, and release decisions. I used AI coding assistants for design, implementation, testing, and documentation, with separate review sessions to evaluate failures, corrective changes, and supporting evidence.

— Takuma Ishii

- **AI assistance.** AI coding assistants were used for design, implementation, tests and documentation. The archived drafts and read choices under `evals/` came from ChatGPT sessions, as described where they are used.
- **Review.** Policy and verifier corrections were checked in separate review sessions that used a different AI coding assistant, reran the tests and applied single-rule mutations to the code. Those sessions reviewed the source repository this project was extracted from. They were AI-assisted reviews run in separate sessions. They are not an independent human audit and not a certification of this repository.
- **Data.** All fixtures are synthetic and were written for this project.
- **Dependencies.** `mcp` (MIT) and `cryptography` (Apache-2.0 OR BSD-3-Clause) are installed from PyPI and are not redistributed here.
- **License.** This project is released under the [MIT License](LICENSE). Copyright (c) 2026 Takuma Ishii.
