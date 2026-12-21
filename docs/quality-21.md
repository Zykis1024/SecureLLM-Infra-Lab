# Control-plane quality baseline

Reviewed the consensus gateway at `561780d` and compared the shared quota branch at
`0d10bd5`. The two branches have different factory and metrics wiring. This change
keeps the workload branch as the integration base. Shared quota remains an
independent experiment pending combined accounting and routing tests.

| Boundary | Failure | Required behavior |
| --- | --- | --- |
| etcd transaction | unexpected success type, missing header or invalid revision | return unavailable and preserve uncertain release for retry |
| etcd negative CAS | protobuf omitted false with valid revision | return conflict without retrying a write |
| etcd response | invalid JSON, duplicate fields, excessive nesting or output over 96 KiB | reject and reap the subprocess |
| cancelled read | child still owns output pipe | drain after kill and wait before returning |

The 96 KiB cap covers the 32 KiB trust state with two layers of base64 encoding.
It applies to single-key reads and the existing fixed write receipts. Revisit it
before adding range queries. The existing outer RPC timeout bounds execution.
Transport failures still cannot justify retrying an ambiguous mutation. A
confirmed release can be retried with the original nonce. An uncertain generation
stays quarantined.

Run `python -m pytest tests/test_control_receipts.py tests/test_distributed.py`
and `python -m pytest` in a configured checkout. The local baseline has 75 focused
and 1,615 total default cases. The strict CI inventory also includes the separate
NeMo suite. Production load and sustained Redis outage tests are outside this run.
