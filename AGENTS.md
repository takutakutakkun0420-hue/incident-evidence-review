# Working on Incident Evidence Review

The repo is a synthetic portfolio project. The default workflow runs without credentials, a network connection, or access to a cluster.

- Read README.md and evals/reference.json before changing policy behavior. Treat labels as acceptance criteria. Explain purposeful changes to a label.
- Reproduce a proposed change with a small case. Record the as-of time, service scope, identifying fields, distinct evidence sources and the expected result before editing the policy.
- Keep externally generated advisory prose subject to the same validator; operational judgments and source facts must remain distinguishable.
- Run python3 -m unittest discover -s tests -v, python3 -m incident_review eval, and python3 tools/build_demo.py. Document the scope of measured results.

A productive next exercise for either coding assistant: propose three genuinely new synthetic counterexamples for an operating team, without inspecting the outcome labels first. Have the project owner select the expected dispositions and useful evidence. Run the policy, record disagreements, and explain which change to the policy or fixture would be justified.
