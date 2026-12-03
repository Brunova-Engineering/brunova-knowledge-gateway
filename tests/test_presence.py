import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace

import httpx
from mcp import Client
from mcp.types import CallToolResult, TextContent

from app import presence
from app.auth.principals import Principal, bind_principal, reset_principal
from app.mcp_server import TOOL_CAPABILITIES, mcp_server


def _capture_presence_tools():
    registered = {}

    class Server:
        def tool(self):
            def register(function):
                registered[function.__name__] = function
                return function

            return register

    presence.register_presence_tools(Server())
    return registered


def test_presence_project_metadata_and_learning_tool_schemas():
    async def scenario():
        async with Client(mcp_server) as client:
            return await client.list_tools()

    tools = {tool.name: tool for tool in asyncio.run(scenario()).tools}
    idea_schema = tools["presence_add_idea"].input_schema
    properties = idea_schema["properties"]
    assert not {"project_origin", "project_evidence", "claim_type", "next_action", "plan_version"} & set(idea_schema["required"])
    assert properties["project_origin"]["anyOf"][0]["enum"] == ["JORGE", "DEV01_HQ"]
    assert properties["project_evidence"]["anyOf"][0]["maxLength"] == 500
    assert properties["claim_type"]["anyOf"][0]["enum"] == ["DEMONSTRATED", "EXTENSION"]
    assert properties["next_action"]["anyOf"][0]["maxLength"] == 250
    assert properties["plan_version"]["anyOf"][0]["type"] == "integer"
    learning_properties = tools["presence_get_learning"].input_schema["properties"]
    assert learning_properties["cycle_id"]["anyOf"][0]["type"] == "string"
    assert learning_properties["after"]["anyOf"][0]["maxLength"] == 128
    assert learning_properties["limit"]["anyOf"][0]["minimum"] == 1
    assert learning_properties["limit"]["anyOf"][0]["maximum"] == 50
    assert TOOL_CAPABILITIES["presence_get_learning"] == "read"


def test_presence_add_idea_passes_optional_metadata_and_keeps_legacy_payload(monkeypatch):
    calls = []

    async def fake_request(method, path, body=None, query_params=None):
        calls.append((method, path, body, query_params))
        return "receipt"

    monkeypatch.setattr(presence, "_request", fake_request)
    tools = _capture_presence_tools()
    common = {
        "command_id": "cmd-1", "title": "A sourced idea", "angle": "A clear editorial angle.",
        "source_url": "https://example.com/source", "source_note": "Original page read and checked.",
    }

    async def scenario():
        await tools["presence_add_idea"](**common)
        await tools["presence_add_idea"](
            **common, project_origin="JORGE", project_evidence="Observed in the project source.",
            claim_type="DEMONSTRATED", next_action="Summarize the result.", plan_version=3,
        )

    asyncio.run(scenario())
    assert calls[0] == ("POST", "/ideas", {
        "commandId": "cmd-1", "title": "A sourced idea", "angle": "A clear editorial angle.",
        "sourceUrl": "https://example.com/source", "sourceNote": "Original page read and checked.",
    }, None)
    assert calls[1][2] == {
        "commandId": "cmd-1", "title": "A sourced idea", "angle": "A clear editorial angle.",
        "sourceUrl": "https://example.com/source", "sourceNote": "Original page read and checked.",
        "projectOrigin": "JORGE", "projectEvidence": "Observed in the project source.",
        "claimType": "DEMONSTRATED", "nextAction": "Summarize the result.", "planVersion": 3,
    }


def test_presence_get_learning_calls_read_only_aggregate_route(monkeypatch):
    calls = []

    async def fake_request(method, path, body=None, query_params=None):
        calls.append((method, path, body, query_params))
        return "aggregate"

    monkeypatch.setattr(presence, "_request", fake_request)
    tools = _capture_presence_tools()
    async def scenario():
        await tools["presence_get_learning"]()
        await tools["presence_get_learning"](cycle_id="cycle-3", after="draft-abc", limit=20)

    asyncio.run(scenario())
    assert calls == [
        ("GET", "/learning", None, None),
        ("GET", "/learning", None, {"cycleId": "cycle-3", "after": "draft-abc", "limit": 20}),
    ]


def test_manual_idea_enrichment_has_exact_bounded_schema_without_priority_or_review_controls():
    async def scenario():
        async with Client(mcp_server) as client:
            return await client.list_tools()

    tools = {tool.name: tool for tool in asyncio.run(scenario()).tools}
    schema = tools["presence_enrich_idea"].input_schema
    assert set(schema["required"]) == {
        "command_id", "idea_id", "expected_updated_at", "reason", "source_url", "source_note",
        "project_origin", "project_evidence", "claim_type", "next_action", "plan_version",
    }
    props = schema["properties"]
    assert set(props) == set(schema["required"])
    assert props["project_evidence"]["maxLength"] == 500
    assert props["next_action"]["maxLength"] == 250
    assert props["source_url"]["pattern"] == "^https://"
    assert props["plan_version"]["minimum"] == 1
    assert not {"priority", "title", "brief", "decision", "publish"} & set(props)
    assert schema["additionalProperties"] is False
    assert TOOL_CAPABILITIES["presence_enrich_idea"] == "update"
    assert "presence_enrich_idea" in presence.TOOLS


def test_manual_idea_enrichment_forwards_same_record_and_cas_to_the_portal(monkeypatch):
    calls = []

    async def fake_request(method, path, body=None, query_params=None):
        calls.append((method, path, body, query_params))
        return "audited-receipt"

    monkeypatch.setattr(presence, "_request", fake_request)
    tools = _capture_presence_tools()
    result = asyncio.run(tools["presence_enrich_idea"](
        command_id="enrich-1", idea_id="manual-idea-1", expected_updated_at="2026-12-03T20:00:00.000Z",
        reason="Read the original material", source_url="https://example.invalid/original",
        source_note="Original public source inspected", project_origin="JORGE",
        project_evidence="Synthetic fixture: observed behavior in a local project test",
        claim_type="DEMONSTRATED", next_action="Prepare a bounded useful example", plan_version=3,
    ))
    assert result == "audited-receipt"
    assert calls == [("POST", "/ideas/manual-idea-1/enrichment", {
        "commandId": "enrich-1", "expectedUpdatedAt": "2026-12-03T20:00:00.000Z",
        "reason": "Read the original material", "sourceUrl": "https://example.invalid/original",
        "sourceNote": "Original public source inspected", "projectOrigin": "JORGE",
        "projectEvidence": "Synthetic fixture: observed behavior in a local project test",
        "claimType": "DEMONSTRATED", "nextAction": "Prepare a bounded useful example", "planVersion": 3,
    }, None)]


def test_presence_learning_http_request_forwards_bounded_query(monkeypatch):
    calls = []
    expected_data = {"schemaVersion": "1", "cycleId": "cycle-3", "summary": {}, "items": [], "nextCursor": None}

    class Response:
        content = b'{"schemaVersion":"1","cycleId":"cycle-3","summary":{},"items":[],"nextCursor":null}'
        status_code = 200

        def json(self):
            return expected_data

    class AsyncClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def request(self, method, url, **kwargs):
            calls.append((method, url, kwargs))
            return Response()

    monkeypatch.setenv("ACQUISITION_PORTAL_ORIGIN", "https://portal.example")
    monkeypatch.setenv("ACQUISITION_PORTAL_SERVICE_TOKEN", "A" * 43)
    monkeypatch.setattr(presence, "active_principal", lambda: SimpleNamespace(type="management"))
    monkeypatch.setattr(presence, "correlation_id", lambda value=None: "cid-test")
    monkeypatch.setattr(presence, "emit_audit_record", lambda **kwargs: None)
    monkeypatch.setattr(presence.httpx, "AsyncClient", AsyncClient)

    result = asyncio.run(presence._request(
        "GET", "/learning", query_params={"cycleId": "cycle-3", "after": "draft-abc", "limit": 20},
    ))
    assert calls[0][0:2] == ("GET", "https://portal.example/api/presence/v1/learning")
    assert calls[0][2]["params"] == {"cycleId": "cycle-3", "after": "draft-abc", "limit": 20}
    assert result.is_error is False


def _enrichment_arguments():
    return {
        "command_id": "synthetic-enrichment-1", "idea_id": "f6394224-3ca9-40b2-b202-954884951f47",
        "expected_updated_at": "2026-12-03T20:00:00.000Z",
        "reason": "Original material verified in this synthetic test",
        "source_url": "https://example.invalid/original",
        "source_note": "An original public source supports the bounded claim",
        "project_origin": "JORGE", "project_evidence": "Synthetic local project observation",
        "claim_type": "DEMONSTRATED", "next_action": "Prepare one useful example", "plan_version": 3,
    }


def test_enrichment_is_hidden_and_denied_for_scoped_principals_before_forwarding(monkeypatch):
    calls = []

    async def unexpected_request(*args, **kwargs):
        calls.append((args, kwargs))
        return CallToolResult(content=[TextContent(type="text", text="must not reach upstream")])

    monkeypatch.setattr(presence, "_request", unexpected_request)

    async def scenario():
        for principal_type in ("developer", "signal_worker", "whatsapp_worker", "crm_worker"):
            principal = replace(Principal.management(), type=principal_type)
            token = bind_principal(principal)
            try:
                async with Client(mcp_server) as client:
                    names = {tool.name for tool in (await client.list_tools()).tools}
                    assert "presence_enrich_idea" not in names
                    result = await client.call_tool("presence_enrich_idea", _enrichment_arguments())
                    assert result.is_error is True
                    assert "tool_denied" in result.content[0].text
            finally:
                reset_principal(token)

    asyncio.run(scenario())
    assert calls == []


def test_enrichment_mcp_validation_blocks_malformed_and_extra_arguments_before_forwarding(monkeypatch):
    calls = []

    async def unexpected_request(*args, **kwargs):
        calls.append((args, kwargs))
        return CallToolResult(content=[TextContent(type="text", text="must not reach upstream")])

    monkeypatch.setattr(presence, "_request", unexpected_request)
    valid = _enrichment_arguments()
    cases = [
        {key: value for key, value in valid.items() if key != "reason"},
        valid | {"idea_id": "../auth/session"},
        valid | {"command_id": "not/a/command"},
        valid | {"source_url": "http://example.invalid/source"},
        valid | {"project_evidence": "x" * 501},
        valid | {"project_origin": "UNVERIFIED"},
        valid | {"claim_type": "PROMISED"},
        valid | {"plan_version": 0},
        valid | {"priority": "HIGH"},
        valid | {"decision": "APPROVED"},
        valid | {"publish": True},
    ]

    async def scenario():
        token = bind_principal(Principal.management())
        try:
            async with Client(mcp_server) as client:
                for arguments in cases:
                    result = await client.call_tool("presence_enrich_idea", arguments)
                    assert result.is_error is True
        finally:
            reset_principal(token)

    asyncio.run(scenario())
    assert calls == []


def test_enrichment_real_mcp_client_preserves_same_id_cas_and_upstream_conflict(monkeypatch):
    calls = []
    args = _enrichment_arguments()
    receipt = {"item": {"id": args["idea_id"], "status": "BACKLOG"},
               "event": {"id": "synthetic-event", "collection": "ideas", "action": "ENRICH"}}

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(200, json=receipt)
        return httpx.Response(409, json={"code": "EDITORIAL_VERSION_CONFLICT", "privateDetail": "not returned"})

    client_factory = httpx.AsyncClient
    monkeypatch.setattr(presence.httpx, "AsyncClient", lambda **kwargs: client_factory(
        transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setenv("ACQUISITION_PORTAL_ORIGIN", "https://portal.example.invalid")
    monkeypatch.setenv("ACQUISITION_PORTAL_SERVICE_TOKEN", "synthetic_service_token_for_local_tests_123456789")
    monkeypatch.setattr(presence, "emit_audit_record", lambda **kwargs: None)

    async def scenario():
        token = bind_principal(Principal.management())
        try:
            async with Client(mcp_server) as client:
                success = await client.call_tool("presence_enrich_idea", args)
                conflict = await client.call_tool("presence_enrich_idea", args)
                return success, conflict
        finally:
            reset_principal(token)

    success, conflict = asyncio.run(scenario())
    assert success.is_error is False
    assert json.loads(success.content[0].text) == {"httpStatus": 200, "data": receipt}
    assert conflict.is_error is True
    rejected = json.loads(conflict.content[0].text)
    assert rejected["httpStatus"] == 409
    assert rejected["data"]["code"] == "EDITORIAL_VERSION_CONFLICT"
    assert "privateDetail" not in rejected["data"]
    assert len(calls) == 2  # One HTTP request per explicit MCP call; no automatic retry.
    for request in calls:
        assert request.method == "POST"
        assert str(request.url) == f"https://portal.example.invalid/api/presence/v1/ideas/{args['idea_id']}/enrichment"
        assert json.loads(request.content) == {
            "commandId": args["command_id"], "expectedUpdatedAt": args["expected_updated_at"],
            "reason": args["reason"], "sourceUrl": args["source_url"], "sourceNote": args["source_note"],
            "projectOrigin": args["project_origin"], "projectEvidence": args["project_evidence"],
            "claimType": args["claim_type"], "nextAction": args["next_action"], "planVersion": args["plan_version"],
        }
        assert request.headers["authorization"].startswith("Bearer ")
        assert "x-presence-human" not in request.headers
