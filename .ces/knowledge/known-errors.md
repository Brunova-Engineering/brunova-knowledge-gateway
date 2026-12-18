# Known-Errors

- **Accepted gap:** Native Google Sheets image insertion and replacement are unsupported under ADR 0001.
- **OpenWA approval propagation: fixed and deployed per 2026-09-07 audit; live message trial unverified:** The former argument-only versus metadata-only contract mismatch caused `openwa_approval_required` despite a supplied reference.
- **Known limitation:** Sheets mutation reports `concurrency_control: none`; validation inspection is a read-time observation, not an atomic write precondition.

## Evidence

- `docs/adr/0001-google-sheets-native-images.md`
- `docs/openwa-approval-propagation.md`
- `app/spreadsheet_production.py`
- `docs/sheets-validation-production-proof.md`

## Checkout review (2026-12-18)

Native Sheets images remain a documented ADR limitation. Sheets inspection and mutation have distinct concurrency guarantees. A missing tool in an initial catalog requires principal/capability/runtime diagnosis before an outage conclusion.

Use the cited tests and current source contract to reproduce a reported failure. Record the observed symptom, exact boundary, confirmed cause, correction and target verification when a new incident is established.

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
