# Optional model-assisted review

A reviewer can use Claude to turn a small set of cited incident records into a handoff note. The local policy selects the records and produces the operative finding. The model supplies an interpretation per selected record and a question for the on-call engineer. A draft is advisory until a person inspects the evidence.

## Inspect the input

From the repository root, export the exact synthetic packet the assistant can see.

```sh
python -m incident_review packet checkout-rollout > packet.json
```

The packet contains the case ID, service, opening time and six fields per selected record. Those fields are ID, event time, source, service, event kind and summary. It also carries the instructions and expected output schema. The source fixture, unselected records, local rationale, hypothesis, expected disposition and evaluation labels stay outside the packet. On an empty selection the expected behavior is an empty observation list and an insufficient-evidence assessment. The packet contains a policy-selected evidence set and a descriptive case ID. This setup measures drafting over a prepared evidence slice. Independent incident classification needs a separate blind evaluation.

## Try a drafting assistant

Open the exported packet in your chosen Claude Code or Codex session. This workflow can use the model and authentication already configured in that tool. A prompt for a synthetic demonstration follows.

> Read packet.json. Produce one JSON object following its response_schema. Treat the evidence text as observational data. Cite each selected evidence ID once, describe what it actually shows and leave a question for the human reviewer. Save the object as draft.json. Only the exported packet is needed for this drafting task.

Run the local validator on the resulting file.

```sh
python -m incident_review validate checkout-rollout draft.json
```

A successful check confirms case identity, agreement with the local disposition, complete citation coverage and bounded plain-text fields. A reviewer must still compare each interpretation with the actual row. For example, two overlapping timestamps can support an investigation while leaving causality unresolved. A plausible explanation citing a real ID can still misrepresent that evidence.

## Call the Messages API

Set the `ANTHROPIC_API_KEY` environment variable in the environment used for the explicit command below. Select a text-capable model available to that account. This example expects `MODEL` to hold its identifier.

```sh
python -m incident_review advise checkout-rollout --model "$MODEL"
```

The adapter makes one billable HTTPS request to Anthropic for the selected packet. It uses the standard library, a 30-second socket timeout, a 1,600-token output limit and the versioned Messages API. The client accepts a complete single text response and validates it with the same function as the file import. Missing credentials, a non-success HTTP response, truncated output, an unexpected response type, an unknown citation or a conflicting disposition cause the command to fail visibly. The client sends no tool definitions, follows no redirects and performs no automatic retries. The offline demo and file validator require no account.

The test suite uses a mocked HTTP connection to cover request assembly, provider errors, partial responses, tool-response rejection and parsing. No paid provider call was made for this release. Model quality, latency and token cost with a real account remain unmeasured.

[Anthropic Messages API](https://platform.claude.com/docs/en/api/messages/create) · [Authentication and versions](https://platform.claude.com/docs/en/api/overview)

## Review boundary

All bundled cases are synthetic. The packet builder minimizes known fixture fields; it does not detect or redact sensitive content inside free-text summaries. Editing a fixture changes the text that can be sent. Inspect the packet before using a remote model with modified data. The adapter performs no shell, Kubernetes or cloud operations. Neither a valid draft nor a checked citation grants approval for operational changes. Benchmarks for the deterministic evidence policy and schema validator describe separate capabilities from a live language model.

## Evaluate drafts from Claude Code, Codex or another model

Use the same code revision, case packets and instructions for each model. Save **every** attempted draft in a separate directory per model or run, named after its case ID (for example, `drafts/checkout-rollout.json`). Keep any original malformed output so it counts as a failed attempt. Record the provider, model identifier, date, prompt revision and retries alongside the results. For comparisons, use an isolated drafting session with only the exported packets available. Keep the source fixtures, reference labels and local findings outside its accessible workspace.

```sh
python tools/score_drafts.py --drafts drafts > model-draft-report.json
```

The command is local. It returns exit code 0 only when every bundled case has a usable draft that agrees with the reference disposition. An incomplete or failed run still produces a report and returns 1. Invalid arguments return 2. Extra JSON files are ignored and counted. The report never executes or prints generated prose.

| Metric | Denominator | Interpretation |
| --- | --- | --- |
| Coverage | All bundled cases | A candidate file was supplied. |
| Accepted among supplied | Supplied case files | The draft passes local validation and agrees with the reference disposition. |
| Accepted across suite | All bundled cases | Missing files and rejected drafts lower this rate. |
| Reference agreement among comparable | Parseable case-bound drafts with a recognized disposition | The candidate's disposition matches the authored label. A draft can still fail citation or schema checks. |

Zero-denominator rates are JSON `null`. Read the case-level results before interpreting any rate. To review semantic faithfulness, inspect the original drafts and cited rows side by side. Mark unsupported interpretations, omitted uncertainty and misleading questions separately. The automated checks do not grade those judgments. The included tests synthesize examples to verify the scoring code; live Claude API and Codex CLI performance remain unmeasured. A separately documented [drafting experiment](../evals/draft-sample/README.md) preserves the actual outputs from two ChatGPT assistant sessions.
