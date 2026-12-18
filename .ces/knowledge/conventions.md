# Conventions

Configuration comes from environment variables and validates required Workspace identity and content limits. Public adapter responses use Pydantic models and include request IDs; source metadata includes classification. Source access fails closed outside registered locations or for blocked IDs. Tests inject an ephemeral gateway token.

## Evidence

- `app/config/settings.py`
- `app/adapters/google_workspace/models.py`
- `app/policies/source_access.py`
- `tests/conftest.py`

## Checkout review (2026-12-18)

Use Pydantic request and response contracts and registered source policy. Derive authorization from the current principal and capability. Preserve correlation identifiers and keep credentials in deployment configuration.

Portable CES content is limited to the root routing instructions, `.ces/repository.json` and the six knowledge domains. `.ces/private/` is locally excluded by CES. Global model configuration and machine registry remain in the user CES home.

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
