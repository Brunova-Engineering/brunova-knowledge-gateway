# Glossary

**Source:** A registered Workspace location used for governed access. **Classification:** Metadata assigned to an authorized source. **Source proposal:** A record in the durable YAML review store. **Artifact ref / sheet ref:** Identifiers used by governed spreadsheet operations. **Approval reference:** An OpenWA scope-binding and provenance value; it is not independent proof of consent.

## Evidence

- `app/policies/source_access.py`
- `app/adapters/google_workspace/models.py`
- `app/source_proposal_store.py`
- `app/spreadsheet_production.py`
- `docs/openwa-approval-propagation.md`

## Checkout review (2026-12-18)

- Source = registered accessible resource.
- catalog = principal-filtered tools and sources.
- adapter = provider integration boundary.
- proposal = durable review item.
- MCP = agent tool protocol.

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
