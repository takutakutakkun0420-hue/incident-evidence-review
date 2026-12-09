# Boundaries and limits

This page states what the code does at its edges and what the project's evidence can and cannot establish. It documents existing behavior. It introduces no new threshold or rule.

## Timestamp boundaries in the snapshot policy

`incident_review/core.py` compares time-zone-aware instants against the snapshot's `opened_at` time (the as-of time).

| Rule | Comparison | At the exact limit |
| --- | --- | --- |
| A row is observed | `0 <= as_of - row <= 30 min` | A row at the as-of instant counts. A row exactly 30 minutes old counts. A row after the as-of time is not observed. |
| Sequence order | `first < second < impact` | Strict. Two rows at the same instant establish no order, so they cannot form a sequence. |
| Sequence span | `impact - first <= 15 min` | Exactly 15 minutes counts. |
| Age of the impact sample | `as_of - impact <= 10 min` | Exactly 10 minutes counts. |
| A conflicting clean observation | `row >= impact` | **A tie counts.** A clean request sample or passing probe at the same instant as the impact sample withholds the supported hypothesis, exactly as a later one does. |
| Healthy pair | Both samples at most 10 minutes old, at most 15 minutes apart | Exactly 10 minutes counts. |
| Impact sample | At least 100 requests and at least 5% failed | Exactly 100 requests and exactly 5% count. |
| Healthy sample | At least 100 requests and at most 1% failed | Exactly 1% counts as healthy. Above 1% is a failure signal. |
| Passing probe | At least 3 attempts, all passed | Exactly 3 counts. |

The result summaries for a withheld hypothesis say "Later request metrics conflict with the impact signal" or "A later observation conflicts with the impact signal". Read "later" there as "at or after the impact sample". The rationale field of the same result already says "at or after".

### Historical impact is not current state

A supported result describes a historical sequence inside the snapshot window: a change, a corroborating signal and an impact sample, in that order. It does not state that the service is failing now, that it has recovered, or how severe the incident is. A later failure sample below the 5% impact floor does not change a supported result and does not establish recovery. A clean observation at or after the impact sample moves the result to insufficient evidence. That is a statement that the snapshot is inconsistent. It is not a recovery finding.

These rules are exercised by `tests/test_policy_boundaries.py`, `tests/test_conflicting_evidence.py` and `tests/test_policy.py`, including the same-instant case.

## Time boundaries in the window reviewer

`incident_review/tool_loop.py` parses clock times (`HH:MM:SSZ`) from the bundled collector formats. The lines carry no date. The checks assume one window inside a single UTC day and do not handle a window that crosses midnight.

| Rule | Comparison | At the exact limit |
| --- | --- | --- |
| Passing probe near the request sample | Absolute difference at most 300 seconds | Exactly 300 seconds counts. |
| Revision chain order | `rollout < readiness failure < request sample` | Strict. |
| Revision chain span | `request sample - rollout <= 900 seconds` | Exactly 900 seconds counts. |

## Time boundaries in the review gate

A signed envelope is accepted when `issued <= now < expiry` and `expiry - issued <= 300 seconds`. The issue instant is included. The expiry instant is excluded. `now` is supplied by the local caller, not by the envelope.

## Session contract for the window reviewer

The supported way to run a window review is `incident_review.tool_loop.review`, which the replay command and the optional live command both use. The contract is:

- **One case per session.** The stdio server is started for one case ID and can return rows for that case only. The loop rejects an observation whose case or source differs from the one requested.
- **One read per source.** The loop rejects a repeated or unknown source with `source_out_of_scope_or_repeated` before any tool call is dispatched. A session therefore holds at most one envelope each for metrics, release and health.
- **A finish is checked against every row the session received.** That includes rows that were not cited.

`validate_finish(action, reads)` is the helper that checks a finish. It expects `reads` to be the history of one such session. It does not enforce that precondition itself. The runtime caller does.

Limits of calling the helper directly, outside that contract:

- If `reads` holds two envelopes for the same source, only the last one is examined. Rows in the earlier envelope are not checked for duplicate IDs or for conflicting observations. A clean-window finish can then be accepted even though an earlier envelope held a failure row.
- Envelopes from more than one case are rejected only on paths that reach the case check. A finish with no metric claim and no metrics rows returns earlier.
- The duplicate-ID rule (`duplicate_observation_id`) applies to the rows the helper examines. It does not apply to rows in a discarded envelope.

Treat `validate_finish` as an internal helper of the session loop. It is not a general-purpose API for externally supplied read histories. A future interface that accepts read histories would need its own repeated-source handling. In-process Python callbacks and a modified server are trusted code. The one-read rule constrains model and replay actions. It is not isolation from arbitrary local code.

## Review receipt terminology

| Term | Meaning in this project |
| --- | --- |
| Signed review envelope | A JSON body (key ID, audience, issue and expiry times, nonce, proposal) plus an Ed25519 signature over its canonical encoding. Built in memory by the demo and the tests. Not stored in this repository. |
| Signature verification | The recorder checks the signature against a configured public key, then the audience, validity interval, nonce and a proposal recomputed from the current case. |
| Outcome summary | `artifacts/review-receipt.json`. The recorded outcome of each of the five demo paths, plus two counts. **It is unsigned.** It holds no envelope, signature, key or nonce. |
| Reviewer label | A free-text label in the browser. A local opinion with no verified identity. |

The demo signs with a disposable key that is generated at run time and discarded. A valid signature shows possession of that key. It does not establish who a person is or what authority they hold. The file name `review-receipt.json` is kept for continuity with the tests. Do not describe that file as a signed receipt.

## What the evidence does not establish

- **Read-only MCP access is not telemetry authentication.** The tools return bundled fixture rows and write nothing. The read-only hint describes tool behavior. It does not authenticate where a row came from.
- **Deterministic validation is not production provenance.** Scope matching, duplicate detection and numeric checks make a decision reproducible on the rows supplied. They do not show that the rows are true or complete.
- **Local hashes are not independent attestation.** The snapshot digest and the policy hash recorded in artifacts are computed locally over local files. They detect change. They are not a third-party attestation of source.
- **A local signature does not establish human identity.** See the receipt terminology above.
- **Synthetic fixtures are not customer incidents.** Every service, timeline, log line and case in this repository was authored for the project. Nothing here came from an employer, a client or a production system.

## Evaluation limits

The numbers below have different denominators and must not be combined.

| Figure | What it counts | What it is not |
| --- | --- | --- |
| 14/14 | Authored snapshot cases whose decision matches the reference label | Not a held-out or independent evaluation. The cases and rules were developed together. |
| 8/8 | Exact reference evidence sets, on the 8 of those 14 cases that have one | Not eight further cases. Not to be added to the 14. |
| 0/8 | Non-supported cases (six ambiguous, two healthy) that the policy wrongly marked supported | Not an operational false-positive rate |
| 50/50 | Deterministic input variations of those 14 cases: 14 order reversals, 14 unrelated-service copies, 22 single-record removals | Not a test of time windows, thresholds or region scope |
| 6/6 dispositions | Cases written by a second assistant while the policy was frozen | Six synthetic cases. Raw label pairs matched on 3/6 before an explicit mapping. |
| 3/5 then 5/5 | Drafts accepted in two ChatGPT sessions on the same five packets | A development sample that was reused after the prompt changed |
| 2 windows | Recorded model read choices replayed over MCP stdio | Chat-relayed choices on two small fixtures |
| 48/49 raw, 48/48 adjusted | Historical targeted mutations detected by the then 74-method suite on an earlier private revision. One survivor was judged equivalent by the reviewing AI session. See the README. | Not a result for the current code. Not exhaustive. Not an independent human determination. |

Later corrections added a check of every received row, a duplicate-ID rule and more regression tests. They strengthened the verifier and the tests. They did not change any of the figures above, and no measured model performance improved.

No model was called through a provider API for any result in this repository. Real-model accuracy, latency and cost are unmeasured. No production deployment, authenticated production telemetry or customer outcome is claimed.
