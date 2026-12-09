# Choosing the next evidence source

The window reviewer investigates a single synthetic service window. The model receives an opaque case ID, service name, a fixed action contract and the results of its previous reads. No policy-selected citations, outcome label or preassigned event kind is in the starting packet. The evidence consists of short synthetic deployment, request-counter and readiness log strings. A separate stdio MCP server fixes the case at startup and offers three zero-argument read tools. The application checks each proposed action before dispatch and accepts one read per source. A fourth model turn is available to return a conclusion.

That session boundary is the supported contract: one case per session, one read per source, enforced by the loop before dispatch. The finish check (`validate_finish`) assumes a read history built by that loop and does not re-check the one-read rule itself. Calling it directly with two reads of the same source is outside the contract, and only the last read of that source is examined. See [boundaries and limits](BOUNDARIES-AND-LIMITS.md#session-contract-for-the-window-reviewer).

## Two recorded decisions

| Window | Source choices in order | Observed requests | Final decision |
| --- | --- | --- | --- |
| R17 | Metrics, release, health | 96 failures / 1,200 | Review the canary revision |
| R29 | Metrics, health | 0 failures / 840 | Seek more evidence; the independent probe was unavailable |

One ChatGPT session in the project conversation received the instructions and case cards, then selected each read after seeing the previous observation. An operator relayed choices as JSON, queried the pinned MCP SDK over stdio, and returned its results to that session. The operator transcribed the decisions and reran them through the harness to check every observation. The run used a manual chat relay. The model had project context, and the two small fixtures and labels were created for this AI-assisted portfolio project. Both final decisions and counter pairs agreed with those labels. This run establishes workflow behavior on those fixtures. It supplies no blinded provider comparison, API latency, provider cost or production performance.

Install the incident project's two pinned requirements in a virtual environment, then run from the repository root:

```sh
python -m incident_review.tool_loop replay
python -m unittest discover -s tests -p test_window_loop.py -v
```

The replay starts a fresh per-case MCP process, enforces the read budget, compares the reproduced observations against both saved transcripts and returns the two decisions' comparisons with the fixed labels. The trace files retain every selected source and final JSON.

## What the numerical check catches

In R17, all the real citation IDs can appear in a draft claiming zero failed requests. The new final-action schema contains an explicit metric reference, request count and failure count. Its verifier parses the cited raw metrics line, checks both integers and rejects a zero claim against the observed 96. The verifier also checks source coverage and the collector formats in these single-day UTC windows. The server pins the metric service and permitted workloads to the case before the session. A clean-window conclusion needs nonzero observed traffic with zero failures and a cited, fully passing probe on the same service within five minutes of the request observation. "No sample" cannot support it. The clean-window check also reads every row the session has already received from the metrics and health sources, cited or not. A request-counter line for the window's service with any failed request, a probe line for that service with a failed attempt, or a readiness failure with unavailable pods on a permitted workload rejects the clean-window conclusion. Rows for another service or workload, unknown formats and "no sample" lines are not counted as conflicts, and the model is not required to cite every row. Row IDs are one citation namespace across the three sources. If two received rows share an ID, every final decision is rejected with `duplicate_observation_id`, whether the rows agree or differ, are cited or uncited, or concern another service. The verifier does not choose between them. The bundled windows hold one row per source, so these rules are exercised by multi-row unit tests, including one that reads a temporary multi-row window through the stdio server, and not by the two recorded traces. Revision review needs a traffic increase, readiness failure on the same workload and revision, and later observed failures, with the three signals spanning at most 15 minutes. It rejects a different revision or workload, out-of-order events, zero unavailable pods and an unknown log format as support for that conclusion. The model can instead request more evidence. These checks are a narrow grammar for the bundled collectors, not general natural-language entailment or root-cause proof. The original advisory interface still supports free-text per-observation interpretations. Factual accuracy of that prose and the semantics of arbitrary release statements require separate evaluation. No model output can change a service or create an approval receipt in the window session.

## Optional Claude API run

```sh
python -m incident_review.tool_loop live R17 --model "$MODEL" --output run-r17.json
```

With `ANTHROPIC_API_KEY` set in the calling shell and a user-selected text model, this explicit command permits up to four billable Messages API calls for the named bundled case. The adapter sends only the fixed instructions, service card and previously selected observations. It receives a JSON action as text and the local runtime dispatches permitted reads over stdio. The local run records the selected model, usage when returned, elapsed milliseconds and provider status for attempts, valid choices and results. The output path must be new. The whole sequence stops on an invalid choice or failed call. The adapter uses the standard-library HTTPS client and was tested with a mock HTTP transport. No live Claude call, provider price or real cluster ingestion was measured in this edition.

[Raw windows and separately stored labels](../evals/tool-loop/) · [Model choices and tool observations](../evals/tool-loop/traces/) · [SDK replay results](../artifacts/tool-loop-replay.json) · [Anthropic Messages API](https://platform.claude.com/docs/en/api/messages/create)
