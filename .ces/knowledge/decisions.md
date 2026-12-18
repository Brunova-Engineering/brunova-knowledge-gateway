# Decisions

- **Explicit; accepted gap:** ADR 0001 excludes native Google Sheets image insert and replace operations and rejects `IMAGE()` with a transient signed URL for v0.27.1.
- **Explicit; deployed per dated audit:** OpenWA writes accept a bounded approval reference through MCP metadata or a compatibility argument; conflicting values are rejected. The 2026-09-07 audit records production deployment, while real delivery verification remained pending.
- **Inference from code; implemented:** Source proposals use Cloud Storage generation preconditions and retry on concurrent updates.
- **Explicit; deployed 2026-11-24:** Brunova POC uses `jorgeaveraf` as universal GitHub transport. A new organizational Context Graph backing must be private, match its protected Core marker and grant effective transport access before Policy activates its release. Panky Actor access remains governed by OIDC and the Context Graph; Nat and Ilian need no individual GitHub login in POC. Provisioning still needs its server-side GitHub credential and a live creation check before it is operational.

## Evidence

- `docs/adr/0001-google-sheets-native-images.md`
- `docs/openwa-approval-propagation.md`
- `app/source_proposal_store.py`
- `policy_backend_v2/repository_publication.py`

## Checkout review (2026-12-18)

Gateway delegates product business state and validates each tool scope. Source proposals use their durable store with concurrency preconditions. Dated approval-propagation notes describe historical compatibility and must be checked against the current tool schema.

This review uses the checked-out source and its cited contracts. A live deployment or enrolled runtime requires its own target readback. Existing dated entries retain their original status and provenance.

## Source evidence

- [README.md](../../README.md)
- [AGENTS.md](../../AGENTS.md)
- [requirements.txt](../../requirements.txt)
- [Dockerfile](../../Dockerfile)
- [policy_backend/tests/test_policy_backend.py](../../policy_backend/tests/test_policy_backend.py)
- [policy_backend_v2/tests/test_decision.py](../../policy_backend_v2/tests/test_decision.py)
- [policy_backend_v2/tests/test_github_repository_lifecycle.py](../../policy_backend_v2/tests/test_github_repository_lifecycle.py)
- [policy_backend_v2/tests/test_governance_contract.py](../../policy_backend_v2/tests/test_governance_contract.py)
- [policy_backend_v2/tests/test_repository_lifecycle.py](../../policy_backend_v2/tests/test_repository_lifecycle.py)
- [policy_backend_v2/tests/test_repository_publication.py](../../policy_backend_v2/tests/test_repository_publication.py)
- [.github/workflows/production-cloud-run.yml](../../.github/workflows/production-cloud-run.yml)
