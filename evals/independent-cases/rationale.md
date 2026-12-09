# Independent incident case labels

Each packet describes a fictional service, using one UTC timeline. The labels and rationales were authored before observing any evaluator outputs.

| Case | Reason for the expected decision |
| --- | --- |
| ind-01 | The newly deployed revision failed readiness before 45 of 500 requests failed. Both deployment records identify preview-731. |
| ind-02 | The same principal lost its binding and then received an access denial on the same resource. The intake endpoint subsequently failed 60 of 400 requests. |
| ind-03 | The named pool had no spare connections and 19 waiting clients. An acquisition from that pool timed out before 93 of 900 searches failed. |
| ind-04 | Revision-specific readiness failures and timeouts on a saturated pool both preceded the errors. The packet gives no evidence that distinguishes which observation explains the customer failures, or whether one led to the other. |
| ind-05 | Forty of 400 reads failed. The revoked binding concerned the archive bucket, while the denial concerned the live bucket. The shared service identity and timing do not connect those two events to the same resource. |
| ind-06 | The service completed all 720 requests, and all 12 probes passed after deployment. These measurements support healthy service during the sampled interval. |
