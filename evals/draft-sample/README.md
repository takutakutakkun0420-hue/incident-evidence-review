# Five-case assistant drafting experiment

A control-flow bug can hide in the meaning of a single label. The first prompt used “supported” for corroborated *incident signals*. The application expected “supported” to mean that **one causal hypothesis** had enough evidence. Two genuine first-response notes picked the former interpretation. Both had credible observations and both were rejected.

## Method

Five cases were selected before the first run to represent an identifiable rollout, competing causes, a misleading identity clue, a healthy service, and missing telemetry. The operational policy chose the evidence slices. Opaque case IDs replaced descriptive filenames. One fresh ChatGPT coding-assistant session received only the five packets and produced one response to each in a single batch. No reference labels, project files or local policy results were supplied. The evaluator then scored the returned objects.

After inspecting the two failures, the instructions were revised to define supported as a single, time-ordered, same-scope causal hypothesis, and to require abstention when the initiating evidence is absent or two mechanisms fit. A second fresh ChatGPT coding-assistant session received the same five packets with the revised instruction. Data, case IDs, response schema and validator were unchanged. Each assistant was instructed to read only its five input files. Files in each responses folder preserve the first submissions. These sessions used ChatGPT as a drafting assistant. They were not calls to the Anthropic API or demonstrations of the installed Claude Code client.

## Results

| Case | Reference | First prompt | Revised prompt |
| --- | --- | --- | --- |
| Checkout rollout | Supported | Supported | Supported |
| Two settlement explanations | Insufficient | Supported | Insufficient |
| Policy change belongs to another service | Insufficient | Supported | Insufficient |
| Healthy catalog window | No impact | No impact | No impact |
| Silent monitor | Insufficient | Insufficient | Insufficient |
| Accepted drafts | | 3/5 | 5/5 |

The settlement note originally cited the correct observations about both mechanisms and asked which requests could be linked to them. Its disposition still claimed support, which contradicted that uncertainty. In the identity case the denial and request failures showed a real symptom but the relevant initiating change was missing. Giving these failures distinct names made the revised instruction testable.

The validator counts structure, correct case binding, disposition agreement and exact selected citation coverage. It cannot verify the semantics of a sentence that cites a real ID. For example, the revised checkout draft infers a possible contribution from readiness failures. Interpreting its causal strength requires reading E2, E3 and E4 together; E4 alone records the failures. This distinction should survive human review.

Both runs used the same five synthetic cases and model outputs can vary. This shows how the defect was identified and the revision behaved on this development sample. It does not estimate improvement on new incidents. A next evaluation should include separately authored cases and repeated attempts; its oracle stays outside the drafting environment.

```sh
python3 tools/replay_draft_sample.py
```

This recomputes the scores against the saved raw responses without calling a model. It checks that the archived packets still carry the same factual contents and that the current instruction matches the recorded second version.
