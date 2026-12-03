# Presence idea enrichment

`presence_enrich_idea` is an `update` tool. It qualifies an existing human idea
after the agent has read the original HTTPS source and actual project evidence.
It does not create a replacement idea, change human priority, approve content,
schedule publication, publish, send messages or spend money.

## Boundary and authority

The path remains Gateway → Portal Backend → Presence Engine:

```text
presence_enrich_idea(idea_id, ...)
POST /api/presence/v1/ideas/{idea_id}/enrichment
```

The Gateway uses its existing dedicated Portal service credential and never
impersonates a human. Management retains the existing Presence allowlist; Panky
retains the current policy check. Developer, Signal, WhatsApp and CRM worker
principals cannot discover or invoke this tool. No direct database, arbitrary
HTTP target or additional credential path is introduced.

## Inputs

All eleven fields are required; additional properties are rejected before the
tool is forwarded, including `priority`, `decision` and `publish`.

| MCP field | Portal JSON field | Bound |
| --- | --- | --- |
| `command_id` | `commandId` | 1–128 characters; identifier syntax |
| `idea_id` | URL path segment | 1–128 characters; identifier syntax, no slashes |
| `expected_updated_at` | `expectedUpdatedAt` | Displayed version token, 20–40 characters |
| `reason` | `reason` | 1–1000 characters |
| `source_url` | `sourceUrl` | HTTPS, 9–1200 characters |
| `source_note` | `sourceNote` | 1–1000 characters |
| `project_origin` | `projectOrigin` | `JORGE` or `DEV01_HQ` |
| `project_evidence` | `projectEvidence` | 1–500 characters |
| `claim_type` | `claimType` | `DEMONSTRATED` or `EXTENSION` |
| `next_action` | `nextAction` | 1–250 characters |
| `plan_version` | `planVersion` | Integer ≥1 |

Evidence must establish the bounded claim. A private artifact locator belongs
in project evidence, not in public copy. Missing or unverified evidence leaves
the idea research-pending; the caller must not invent proof to advance it.

The Engine owns eligibility (`RESEARCH_REQUIRED`), canonical timestamp checking,
current-plan validation, optimistic concurrency, idempotency and immutable audit.
The Gateway maps fields without rewriting them. A successful Engine response is
`200 { "item": object, "event": object }`; the Gateway wraps it as
`{ "httpStatus": 200, "data": { "item": object, "event": object } }`.
Missing or stale CAS returns `409 EDITORIAL_VERSION_CONFLICT`; a stale plan
returns `409 WORK_PLAN_VERSION_CONFLICT`; an ineligible idea returns
`409 IDEA_NOT_ENRICHABLE`. Non-2xx results have `isError: true` and bounded error
codes; private upstream error details are omitted.

Retry an uncertain operation with the exact original command ID and payload.
The Gateway performs one HTTP request per explicit call, without automatic
retry or redirects. A conflict remains a conflict: read the idea and current
plan before deciding what to submit next. Never substitute another idea ID or
human priority to make a stale request succeed.

## Repeatable local verification

```sh
.venv/bin/python -m pytest -q tests/test_presence.py
.venv/bin/python -m pytest -q
```

The focused suite uses the actual in-process MCP server and MCP `Client` to
verify catalog filtering, forced-call denial and malformed/extra-input rejection
before forwarding. A separate case runs that client through the real Gateway
HTTP adapter with `httpx.MockTransport`: it checks the exact same-ID path, CAS
and evidence mapping, one request per call, receipt handling and preservation
of an upstream conflict.

This is local protocol and adapter evidence, not a live Portal/Engine mutation.
It does not by itself prove Engine audit persistence, same-record advancement,
priority preservation or actual production permissions. Those guarantees need
the corresponding upstream Engine tests and the deployed authorized workflow.
The existing production verifier remains scoped to its Signal-only principal.
